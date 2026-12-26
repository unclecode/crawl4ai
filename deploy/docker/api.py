import os
import json
import asyncio
from typing import List, Tuple, Dict
from functools import partial
from uuid import uuid4
from datetime import datetime, timezone
from base64 import b64encode

import logging
from typing import Optional, AsyncGenerator
from urllib.parse import unquote
from fastapi import HTTPException, Request, status
from fastapi.background import BackgroundTasks
from fastapi.responses import JSONResponse
from redis import asyncio as aioredis

from crawl4ai import (
    AsyncWebCrawler,
    CrawlerRunConfig,
    LLMExtractionStrategy,
    CacheMode,
    BrowserConfig,
    MemoryAdaptiveDispatcher,
    RateLimiter, 
    LLMConfig,
    CrawlResult,
)
from crawl4ai.async_configs import (
    UNTRUSTED_FIELD_ALLOWLIST,
    Provenance,
    UntrustedConfigError,
)
from crawl4ai.async_crawler_strategy import request_hooks
from hook_registry import build_declarative_hooks, HookValidationError
from llm_broker import LLMProviderNotAllowed
from crawl4ai.utils import perform_completion_with_backoff


def _enqueue_job(background_tasks, factory, principal=None):
    """Submit a background job to the bounded work queue (per-principal quota).

    Falls back to FastAPI BackgroundTasks when the queue isn't running (tests /
    no lifespan). Maps queue/quota limits to HTTP 503 / 429.
    """
    from work_queue import get_job_queue, QueueFull, QuotaExceeded
    q = get_job_queue()
    if q is None or not q.started:
        background_tasks.add_task(factory)
        return
    try:
        q.submit(factory, principal)
    except QuotaExceeded:
        raise HTTPException(status_code=429, detail="Too many concurrent jobs for this caller")
    except QueueFull:
        raise HTTPException(
            status_code=503, detail="Server busy, retry later",
            headers={"Retry-After": "5"},
        )


def _attach_declarative_hooks(hooks_config: Optional[dict]) -> dict:
    """Build server-authored hooks from declarative specs and scope them to this
    request. The crawler strategy is pooled and shared between callers, so the
    hooks go in the request_hooks ContextVar, never on the strategy; a request
    without hooks sets {} so it runs none.

    Raises HookValidationError on an unknown action / invalid params, which the
    handlers map to HTTP 400.
    """
    specs = (hooks_config or {}).get("hooks", []) or []
    hooks = build_declarative_hooks(specs) if specs else {}
    request_hooks.set(hooks)
    return {"status": "success", "attached": list(hooks.keys())}
from crawl4ai.content_filter_strategy import (
    PruningContentFilter,
    BM25ContentFilter,
    LLMContentFilter
)
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy

from utils import (
    TaskStatus,
    FilterType,
    get_base_url,
    is_task_id,
    should_cleanup_task,
    decode_redis_hash,
    get_llm_api_key,
    validate_llm_provider,
    get_llm_temperature,
    get_llm_base_url,
    get_redis_task_ttl,
    validate_url_destination,
    datetime_handler,
)
from webhook import WebhookDeliveryService

import psutil, time

logger = logging.getLogger(__name__)


def _raise_for_crawl_failure(result):
    if not result.success:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=result.error_message,
        )


# --- Helper to get memory ---
def _get_memory_mb():
    try:
        return psutil.Process().memory_info().rss / (1024 * 1024)
    except Exception as e:
        logger.warning(f"Could not get memory info: {e}")
        return None


async def hset_with_ttl(redis, key: str, mapping: dict, config: dict):
    """Set Redis hash with automatic TTL expiry.

    Args:
        redis: Redis client instance
        key: Redis key (e.g., "task:abc123")
        mapping: Hash field-value mapping
        config: Application config containing redis.task_ttl_seconds
    """
    await redis.hset(key, mapping=mapping)
    ttl = get_redis_task_ttl(config)
    if ttl > 0:
        await redis.expire(key, ttl)


async def handle_llm_qa(
    url: str,
    query: str,
    config: dict,
    provider: Optional[str] = None,
    temperature: Optional[float] = None,
    base_url: Optional[str] = None,
) -> str:
    """Process QA using LLM with crawled content as context."""
    from crawler_pool import get_crawler, release_crawler
    crawler = None
    try:
        if not url.startswith(('http://', 'https://')) and not url.startswith(("raw:", "raw://")):
            url = 'https://' + url
        validate_url_destination(url)
        # Extract base URL by finding last '?q=' occurrence
        last_q_index = url.rfind('?q=')
        if last_q_index != -1:
            url = url[:last_q_index]

        # Get markdown content (use default config)
        from utils import load_config
        cfg = load_config()
        browser_cfg = BrowserConfig(
            extra_args=cfg["crawler"]["browser"].get("extra_args", []),
            **cfg["crawler"]["browser"].get("kwargs", {}),
        )
        from egress_broker import enforce_egress
        enforce_egress(browser_cfg)
        crawler = await get_crawler(browser_cfg)
        result = await crawler.arun(url)
        _raise_for_crawl_failure(result)
        content = result.markdown.fit_markdown or result.markdown.raw_markdown

        # Create prompt and get LLM response
        prompt = f"""Use the following content as context to answer the question.
    Content:
    {content}

    Question: {query}

    Answer:"""

        # Provider by name only; base_url/api_token are server-derived. A
        # request-supplied base_url is ignored (it was the key-exfil vector).
        from llm_broker import resolve_llm
        llm = resolve_llm(config, provider)
        response = perform_completion_with_backoff(
            provider=llm["provider"],
            prompt_with_variables=prompt,
            api_token=llm["api_token"],
            temperature=temperature or llm["temperature"],
            base_url=llm["base_url"],
            base_delay=config["llm"].get("backoff_base_delay", 2),
            max_attempts=config["llm"].get("backoff_max_attempts", 3),
            exponential_factor=config["llm"].get("backoff_exponential_factor", 2)
        )

        return response.choices[0].message.content
    except HTTPException:
        raise
    except LLMProviderNotAllowed as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"QA processing error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
    finally:
        if crawler:
            await release_crawler(crawler)

async def process_llm_extraction(
    redis: aioredis.Redis,
    config: dict,
    task_id: str,
    url: str,
    instruction: str,
    schema: Optional[str] = None,
    cache: str = "0",
    provider: Optional[str] = None,
    webhook_config: Optional[Dict] = None,
    temperature: Optional[float] = None,
    base_url: Optional[str] = None
) -> None:
    """Process LLM extraction in background."""
    # Initialize webhook service
    webhook_service = WebhookDeliveryService(config)

    try:
        # Validate provider
        is_valid, error_msg = validate_llm_provider(config, provider)
        if not is_valid:
            await hset_with_ttl(redis, f"task:{task_id}", {
                "status": TaskStatus.FAILED,
                "error": error_msg
            }, config)

            # Send webhook notification on failure
            await webhook_service.notify_job_completion(
                task_id=task_id,
                task_type="llm_extraction",
                status="failed",
                urls=[url],
                webhook_config=webhook_config,
                error=error_msg
            )
            return
        # Provider by name only; base_url/api_token server-derived (no exfil).
        from llm_broker import resolve_llm
        _llm = resolve_llm(config, provider)
        llm_strategy = LLMExtractionStrategy(
            llm_config=LLMConfig(
                provider=_llm["provider"],
                api_token=_llm["api_token"],
                temperature=temperature or _llm["temperature"],
                base_url=_llm["base_url"],
            ),
            instruction=instruction,
            schema=json.loads(schema) if schema else None,
        )

        cache_mode = CacheMode.ENABLED if cache == "1" else CacheMode.WRITE_ONLY

        # Re-validate the destination at fetch time (the enqueue-time check is a
        # TOCTOU seed-only guard) and pin egress so the background fetch cannot
        # be rebound/redirected to an internal target.
        validate_url_destination(url)
        from utils import load_config as _load_config
        _wcfg = _load_config()
        worker_browser_cfg = BrowserConfig(
            extra_args=_wcfg["crawler"]["browser"].get("extra_args", []),
            **_wcfg["crawler"]["browser"].get("kwargs", {}),
        )
        from egress_broker import enforce_egress
        enforce_egress(worker_browser_cfg)
        async with AsyncWebCrawler(config=worker_browser_cfg) as crawler:
            result = await crawler.arun(
                url=url,
                config=CrawlerRunConfig(
                    extraction_strategy=llm_strategy,
                    scraping_strategy=LXMLWebScrapingStrategy(),
                    cache_mode=cache_mode
                )
            )

        if not result.success:
            await hset_with_ttl(redis, f"task:{task_id}", {
                "status": TaskStatus.FAILED,
                "error": result.error_message
            }, config)

            # Send webhook notification on failure
            await webhook_service.notify_job_completion(
                task_id=task_id,
                task_type="llm_extraction",
                status="failed",
                urls=[url],
                webhook_config=webhook_config,
                error=result.error_message
            )
            return

        try:
            content = json.loads(result.extracted_content)
        except json.JSONDecodeError:
            content = result.extracted_content

        result_data = {"extracted_content": content}

        await hset_with_ttl(redis, f"task:{task_id}", {
            "status": TaskStatus.COMPLETED,
            "result": json.dumps(content)
        }, config)

        # Send webhook notification on successful completion
        await webhook_service.notify_job_completion(
            task_id=task_id,
            task_type="llm_extraction",
            status="completed",
            urls=[url],
            webhook_config=webhook_config,
            result=result_data
        )

    except Exception as e:
        logger.error(f"LLM extraction error: {str(e)}", exc_info=True)
        await hset_with_ttl(redis, f"task:{task_id}", {
            "status": TaskStatus.FAILED,
            "error": str(e)
        }, config)

        # Send webhook notification on failure
        await webhook_service.notify_job_completion(
            task_id=task_id,
            task_type="llm_extraction",
            status="failed",
            urls=[url],
            webhook_config=webhook_config,
            error=str(e)
        )

async def handle_markdown_request(
    url: str,
    filter_type: FilterType,
    query: Optional[str] = None,
    cache: str = "0",
    config: Optional[dict] = None,
    provider: Optional[str] = None,
    temperature: Optional[float] = None,
    base_url: Optional[str] = None
) -> str:
    """Handle markdown generation requests."""
    crawler = None
    try:
        # Validate provider if using LLM filter
        if filter_type == FilterType.LLM:
            is_valid, error_msg = validate_llm_provider(config, provider)
            if not is_valid:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=error_msg
                )
        decoded_url = unquote(url)
        if not decoded_url.startswith(('http://', 'https://')) and not decoded_url.startswith(("raw:", "raw://")):
            decoded_url = 'https://' + decoded_url
        validate_url_destination(decoded_url)

        if filter_type == FilterType.RAW:
            md_generator = DefaultMarkdownGenerator()
        else:
            # Provider by name only; base_url/api_token are server-derived.
            from llm_broker import resolve_llm
            _llm = resolve_llm(config, provider)
            content_filter = {
                FilterType.FIT: PruningContentFilterLXML(),
                FilterType.BM25: BM25ContentFilter(user_query=query or ""),
                FilterType.LLM: LLMContentFilter(
                    llm_config=LLMConfig(
                        provider=_llm["provider"],
                        api_token=_llm["api_token"],
                        temperature=temperature or _llm["temperature"],
                        base_url=_llm["base_url"],
                    ),
                    instruction=query or "Extract main content"
                )
            }[filter_type]
            md_generator = DefaultMarkdownGenerator(content_filter=content_filter)

        cache_mode = CacheMode.ENABLED if cache == "1" else CacheMode.WRITE_ONLY

        from crawler_pool import get_crawler, release_crawler
        from utils import load_config as _load_config
        _cfg = _load_config()
        browser_cfg = BrowserConfig(
            extra_args=_cfg["crawler"]["browser"].get("extra_args", []),
            **_cfg["crawler"]["browser"].get("kwargs", {}),
        )
        from egress_broker import enforce_egress
        enforce_egress(browser_cfg)
        crawler = await get_crawler(browser_cfg)
        result = await crawler.arun(
            url=decoded_url,
            config=CrawlerRunConfig(
                markdown_generator=md_generator,
                scraping_strategy=LXMLWebScrapingStrategy(),
                cache_mode=cache_mode
            )
        )

        _raise_for_crawl_failure(result)

        return (result.markdown.raw_markdown
               if filter_type == FilterType.RAW
               else result.markdown.fit_markdown)

    except HTTPException:
        raise
    except LLMProviderNotAllowed as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Markdown error: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )
    finally:
        if crawler:
            await release_crawler(crawler)

async def handle_llm_request(
    redis: aioredis.Redis,
    background_tasks: BackgroundTasks,
    request: Request,
    input_path: str,
    query: Optional[str] = None,
    schema: Optional[str] = None,
    cache: str = "0",
    config: Optional[dict] = None,
    provider: Optional[str] = None,
    webhook_config: Optional[Dict] = None,
    temperature: Optional[float] = None,
    api_base_url: Optional[str] = None,
    requester: Optional[str] = None,
    is_admin: bool = False,
) -> JSONResponse:
    """Handle LLM extraction requests."""
    base_url = get_base_url(request)

    try:
        if is_task_id(input_path):
            return await handle_task_status(
                redis, input_path, base_url,
                requester=requester, is_admin=is_admin,
            )

        if not query:
            return JSONResponse({
                "message": "Please provide an instruction",
                "_links": {
                    "example": {
                        "href": f"{base_url}/llm/{input_path}?q=Extract+main+content",
                        "title": "Try this example"
                    }
                }
            })

        return await create_new_task(
            redis,
            background_tasks,
            input_path,
            query,
            schema,
            cache,
            base_url,
            config,
            provider,
            webhook_config,
            temperature,
            api_base_url,
            owner=requester,
        )

    except HTTPException:
        raise  # 429/503 (queue/quota), 400, etc. - don't mask as 500
    except Exception as e:
        logger.error(f"LLM endpoint error: {str(e)}", exc_info=True)
        return JSONResponse({
            "error": str(e),
            "_links": {
                "retry": {"href": str(request.url)}
            }
        }, status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)

async def handle_task_status(
    redis: aioredis.Redis,
    task_id: str,
    base_url: str,
    *,
    keep: bool = False,
    requester: Optional[str] = None,
    is_admin: bool = False,
) -> JSONResponse:
    """Handle task status check requests.

    Enforces ownership: a task records the `owner` (principal sub) that created
    it; a different requester gets 404 (not 403, so task existence is not
    revealed). Admin-scope principals may read any task.
    """
    task = await redis.hgetall(f"task:{task_id}")
    if not task:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found"
        )

    task = decode_redis_hash(task)

    owner = task.get("owner")
    if owner and not is_admin and owner != requester:
        # Do not leak existence of someone else's task.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Task not found"
        )

    response = create_task_response(task, task_id, base_url)

    if task["status"] in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
        if not keep and should_cleanup_task(task["created_at"]):
            await redis.delete(f"task:{task_id}")

    return JSONResponse(response)

async def create_new_task(
    redis: aioredis.Redis,
    background_tasks: BackgroundTasks,
    input_path: str,
    query: str,
    schema: Optional[str],
    cache: str,
    base_url: str,
    config: dict,
    provider: Optional[str] = None,
    webhook_config: Optional[Dict] = None,
    temperature: Optional[float] = None,
    api_base_url: Optional[str] = None,
    owner: Optional[str] = None,
) -> JSONResponse:
    """Create and initialize a new task."""
    decoded_url = unquote(input_path)
    if not decoded_url.startswith(('http://', 'https://')) and not decoded_url.startswith(("raw:", "raw://")):
        decoded_url = 'https://' + decoded_url
    validate_url_destination(decoded_url)

    from datetime import datetime
    task_id = f"llm_{int(datetime.now().timestamp())}_{id(background_tasks)}"

    task_data = {
        "status": TaskStatus.PROCESSING,
        "created_at": datetime.now().isoformat(),
        "url": decoded_url
    }
    if owner:
        task_data["owner"] = owner

    # Store webhook config if provided
    if webhook_config:
        task_data["webhook_config"] = json.dumps(webhook_config)

    await hset_with_ttl(redis, f"task:{task_id}", task_data, config)

    try:
        _enqueue_job(
            background_tasks,
            lambda: process_llm_extraction(
                redis, config, task_id, decoded_url, query, schema, cache,
                provider, webhook_config, temperature, api_base_url,
            ),
            principal=owner,
        )
    except HTTPException:
        # Don't leave an orphan PROCESSING task if we refused to enqueue.
        await redis.delete(f"task:{task_id}")
        raise

    return JSONResponse({
        "task_id": task_id,
        "status": TaskStatus.PROCESSING,
        "url": decoded_url,
        "_links": {
            "self": {"href": f"{base_url}/llm/{task_id}"},
            "status": {"href": f"{base_url}/llm/{task_id}"}
        }
    })

def create_task_response(task: dict, task_id: str, base_url: str) -> dict:
    """Create response for task status check."""
    response = {
        "task_id": task_id,
        "status": task["status"],
        "created_at": task["created_at"],
        "url": task["url"],
        "_links": {
            "self": {"href": f"{base_url}/llm/{task_id}"},
            "refresh": {"href": f"{base_url}/llm/{task_id}"}
        }
    }

    if task["status"] == TaskStatus.COMPLETED:
        response["result"] = json.loads(task["result"])
    elif task["status"] == TaskStatus.FAILED:
        response["error"] = task["error"]

    return response

async def _dispose_crawler(crawler):
    """Close a dedicated PDF crawler (not pooled) or release a pooled one."""
    from crawl4ai.processors.pdf import PDFCrawlerStrategy
    from crawler_pool import release_crawler
    if isinstance(crawler.crawler_strategy, PDFCrawlerStrategy):
        await crawler.close()
    else:
        await release_crawler(crawler)

def _publish_downloaded_artifacts(result_dict: dict) -> None:
    """Move local downloaded_files into the sandboxed artifact store.

    Replaces internal server filesystem paths in ``downloaded_files`` with
    authenticated ``/artifacts/{artifact_id}`` URLs and populates
    ``downloaded_artifacts`` metadata so remote API callers can retrieve bytes.
    """
    downloaded_files = result_dict.get("downloaded_files")
    if not downloaded_files:
        return

    from artifacts import store_downloaded_file, ArtifactNotFound

    artifacts_meta = []
    artifact_urls = []
    for item in downloaded_files:
        if not isinstance(item, str):
            continue
        if item.startswith("/artifacts/"):
            artifact_urls.append(item)
            continue
        try:
            meta = store_downloaded_file(item)
        except (FileNotFoundError, ArtifactNotFound):
            continue
        finally:
            try:
                if os.path.isabs(item) and not os.path.islink(item):
                    os.unlink(item)
            except OSError:
                pass
        artifacts_meta.append(meta)
        artifact_urls.append(meta["url"])

    result_dict["downloaded_files"] = artifact_urls or None
    if artifacts_meta:
        result_dict["downloaded_artifacts"] = artifacts_meta


def _serialize_crawl_result(result, is_pdf_crawl: bool = False) -> dict:
    """Normalize a CrawlResult (or dict) into a JSON-safe API result dict."""
    from utils import datetime_handler

    if hasattr(result, "model_dump"):
        result_dict = result.model_dump()
    elif isinstance(result, dict):
        result_dict = result
    else:
        logger.warning(f"Unexpected result type: {type(result)}")
        result_dict = {
            "url": str(result) if hasattr(result, "__str__") else "unknown",
            "success": False,
            "error_message": f"Unexpected result type: {type(result).__name__}",
        }

    # if fit_html is not a string, set it to None to avoid serialization errors
    if "fit_html" in result_dict and not (
        result_dict["fit_html"] is None or isinstance(result_dict["fit_html"], str)
    ):
        result_dict["fit_html"] = None

    # If PDF exists, encode it to base64
    if result_dict.get("pdf") is not None and isinstance(result_dict.get("pdf"), bytes):
        result_dict["pdf"] = b64encode(result_dict["pdf"]).decode("utf-8")

    _publish_downloaded_artifacts(result_dict)

    if is_pdf_crawl:
        # PDF metadata contains datetimes that JSONResponse can't serialize
        result_dict = json.loads(json.dumps(result_dict, default=datetime_handler))

    return result_dict


async def stream_results(crawler: AsyncWebCrawler, results_gen: AsyncGenerator) -> AsyncGenerator[bytes, None]:
    """Stream results with heartbeats and completion markers."""
    import json
    from utils import datetime_handler

    try:
        async for result in results_gen:
            try:
                server_memory_mb = _get_memory_mb()
                result_dict = _serialize_crawl_result(result)
                result_dict['server_memory_mb'] = server_memory_mb
                logger.info(f"Streaming result for {result_dict.get('url', 'unknown')}")
                data = json.dumps(result_dict, default=datetime_handler) + "\n"
                yield data.encode('utf-8')
            except Exception as e:
                logger.error(f"Serialization error: {e}")
                error_response = {"error": str(e), "url": getattr(result, 'url', 'unknown')}
                yield (json.dumps(error_response) + "\n").encode('utf-8')

        yield json.dumps({"status": "completed"}).encode('utf-8')
        
    except asyncio.TimeoutError:
        yield json.dumps({"status": "error", "error": "Crawl exceeded the time limit"}).encode('utf-8')
    except asyncio.CancelledError:
        logger.warning("Client disconnected during streaming")
    finally:
        if crawler:
            await _dispose_crawler(crawler)


# Never taken from base_config: the route (stream) and the one-URL check (deep
# crawl) belong to the request, and the deprecated cache flags raise when set.
_BASE_CONFIG_EXCLUDED = {
    "stream",
    "deep_crawl_strategy",
    *CrawlerRunConfig._UNWANTED_PROPS,
}


def _sent_crawler_fields(raw: dict) -> set:
    """Fields the client set, read where CrawlerRunConfig.load() reads them.
    A field the untrusted gate drops was not set by the client."""
    if raw.get("type") == "dict" and "value" in raw:
        raw = raw["value"]
    elif "type" in raw and "params" in raw:
        raw = dict(raw["params"])  # a dict or key/value pairs
    return UNTRUSTED_FIELD_ALLOWLIST["CrawlerRunConfig"].intersection(raw)


def _load_crawler_config(raw: dict, base_config: Optional[dict]) -> CrawlerRunConfig:
    """Load a request's crawler config, then fill in the server's base_config.

    A None or "" field takes the base value. So does a field the client did not
    send, when the base value is a bool, number or text of the default's type (an
    int also fits a float): a False or 0 default is no reason to skip it (#2121).
    A value the client sent wins (#1505)."""
    cfg = CrawlerRunConfig.load(raw, provenance=Provenance.UNTRUSTED)
    sent = _sent_crawler_fields(raw)
    for key, value in (base_config or {}).items():
        if key in _BASE_CONFIG_EXCLUDED or not hasattr(cfg, key):
            continue
        if key == "fetch_ssl_certificate" and cfg.deep_crawl_strategy is not None:
            continue  # a request may not combine these two; do not add the other half
        current = getattr(cfg, key)
        types = (type(value), type(current))
        same_type = types[0] is types[1] or types == (int, float)
        fills_default = (
            key not in sent
            and same_type
            and isinstance(value, (int, float, str))  # bool is an int
            and value != ""
        )
        if current is None or current == "" or fills_default:
            setattr(cfg, key, value)
    return cfg


def _load_crawler_configs(
    crawler_configs: List[dict],
    base_config: Optional[dict] = None,
    stream: bool = False,
) -> List[CrawlerRunConfig]:
    """Deserialize a per-URL crawler_configs list under the untrusted gate.
    Shared by the streaming and non-streaming crawl handlers so both apply the
    same boundary and wire the PDF URL validator into every entry."""
    from crawl4ai.processors.pdf import PDFContentScrapingStrategy

    config_list = [_load_crawler_config(cc, base_config) for cc in crawler_configs]
    for cfg in config_list:
        if cfg.deep_crawl_strategy is not None:
            raise HTTPException(status_code=400, detail="Deep crawling supports exactly one URL per request.")
        # SSRF: per-URL PDF strategies need the validator wired too
        if isinstance(cfg.scraping_strategy, PDFContentScrapingStrategy):
            cfg.scraping_strategy.url_validator = validate_url_destination
        if stream:
            # arun_many takes the stream flag from the first config of a list.
            cfg.stream = True
    return config_list


def _needs_pdf_crawler(
    crawler_config: CrawlerRunConfig,
    config_list: Optional[List[CrawlerRunConfig]] = None,
) -> bool:
    """Whether the crawl runs on PDFCrawlerStrategy. A per-URL list decides when
    present, since it is what arun_many runs. One crawler serves every URL of a
    request, so a list mixing PDF and browser entries is refused rather than run
    on the wrong one."""
    from crawl4ai.processors.pdf import PDFContentScrapingStrategy

    configs = config_list or [crawler_config]
    pdf = [
        isinstance(cfg.scraping_strategy, PDFContentScrapingStrategy) for cfg in configs
    ]
    if any(pdf) and not all(pdf):
        raise HTTPException(
            status_code=400,
            detail="crawler_configs cannot mix PDFContentScrapingStrategy with other scraping strategies in one request",
        )
    return all(pdf)


async def _with_deadline(gen: AsyncGenerator, seconds: float) -> AsyncGenerator:
    """Stop a result stream once its wall-clock budget is spent (raises TimeoutError)."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    try:
        while True:
            try:
                yield await asyncio.wait_for(gen.__anext__(), max(end - loop.time(), 0))
            except StopAsyncIteration:
                return
    finally:
        await gen.aclose()


def _normalize_and_validate_seeds(urls: List[str]) -> Tuple[List[str], List[CrawlResult]]:
    """Prefix bare hosts with https:// and SSRF-validate every seed URL's
    destination. Shared by the streaming and non-streaming crawl handlers so a
    new entry point cannot silently skip the destination check.

    Returns (allowed, refused): a refused seed becomes a failed CrawlResult so
    one bad seed does not sink the batch. If no seed is allowed, the first
    refusal is raised (400), as before."""
    urls = [('https://' + url) if not url.startswith(('http://', 'https://')) and not url.startswith(("raw:", "raw://")) else url for url in urls]
    allowed, refused, first_error = [], [], None
    for url in urls:
        try:
            validate_url_destination(url)
            allowed.append(url)
        except HTTPException as e:
            first_error = first_error or e
            refused.append(CrawlResult(url=url, html="", success=False, error_message=e.detail))
    if first_error and not allowed:
        raise first_error
    return allowed, refused


async def handle_crawl_request(
    urls: List[str],
    browser_config: dict,
    crawler_config: dict,
    config: dict,
    hooks_config: Optional[dict] = None,
    crawler_configs: Optional[List[dict]] = None,
) -> dict:
    """Handle non-streaming crawl requests with optional hooks."""
    # Track request start
    request_id = f"req_{uuid4().hex[:8]}"
    crawler = None
    is_pdf_crawl = False
    try:
        from monitor import get_monitor
        await get_monitor().track_request_start(
            request_id, "/crawl", urls[0] if urls else "batch", browser_config
        )
    except:
        pass  # Monitor not critical

    start_mem_mb = _get_memory_mb() # <--- Get memory before
    start_time = time.time()
    mem_delta_mb = None
    peak_mem_mb = start_mem_mb
    end_status = 499  # if no branch below sets one, the client went away (cancelled)

    try:
        # The seed check resolves DNS (blocking): run it in the egress DNS pool,
        # not on the event loop (#2423).
        from egress_broker import DNS_POOL

        urls, refused = await asyncio.get_running_loop().run_in_executor(
            DNS_POOL, _normalize_and_validate_seeds, urls
        )
        browser_config = BrowserConfig.load(browser_config, provenance=Provenance.UNTRUSTED)
        base_config = config["crawler"]["base_config"]
        crawler_config = _load_crawler_config(crawler_config, base_config)
        from egress_broker import enforce_egress
        enforce_egress(browser_config)
        from governor import clamp_deep_crawl, deep_crawl_limits
        clamp_deep_crawl(crawler_config, **deep_crawl_limits(config))
        if crawler_config.deep_crawl_strategy is not None and len(urls) + len(refused) != 1:
            raise HTTPException(status_code=400, detail="Deep crawling supports exactly one URL per request.")

        dispatcher = MemoryAdaptiveDispatcher(
            memory_threshold_percent=config["crawler"]["memory_threshold_percent"],
            rate_limiter=RateLimiter(
                base_delay=tuple(config["crawler"]["rate_limiter"]["base_delay"])
            ) if config["crawler"]["rate_limiter"]["enabled"] else None
        )
        
        # Per-URL config list: deserialize each and apply base_config. Loaded
        # before a crawler is chosen, because the list decides which one runs.
        config_list = (
            _load_crawler_configs(crawler_configs, base_config)
            if crawler_configs
            else None
        )

        from crawler_pool import get_crawler, release_crawler
        from crawl4ai.processors.pdf import PDFContentScrapingStrategy, PDFCrawlerStrategy
        is_pdf_crawl = _needs_pdf_crawler(crawler_config, config_list)
        if is_pdf_crawl:
            if hooks_config:
                # PDFCrawlerStrategy has no browser page, so hooks can't attach to it
                raise HTTPException(status_code=400, detail="Hooks are not supported with PDFContentScrapingStrategy")
            # SSRF protection: vet the PDF download URL and every redirect hop
            if isinstance(crawler_config.scraping_strategy, PDFContentScrapingStrategy):
                crawler_config.scraping_strategy.url_validator = validate_url_destination
            # Use PDFCrawlerStrategy when scraping PDFs, as headless Chromium can't render PDFs inline
            crawler = AsyncWebCrawler(crawler_strategy=PDFCrawlerStrategy())
            await crawler.start()
        else:
            crawler = await get_crawler(browser_config)

        # Scope declarative hooks to this request ({} when none were sent)
        hooks_status = _attach_declarative_hooks(hooks_config)
        if hooks_config:
            logger.info(f"Hooks attachment status: {hooks_status['status']}")

        # Build the config(s) to pass to arun/arun_many
        if config_list:
            effective_config = config_list
        else:
            # Single config (original behavior)
            effective_config = crawler_config

        results = []
        # arun takes one config, so a per-URL list goes to arun_many even for
        # a single URL; arun_many matches each URL against the list.
        use_many = len(urls) > 1 or isinstance(effective_config, list)
        func = getattr(crawler, "arun_many" if use_many else "arun")
        partial_func = partial(func,
                                urls if use_many else urls[0],
                                config=effective_config,
                                dispatcher=dispatcher)
        # Optional per-crawl wall-clock deadline (config limits.wall_clock_s; 0 = none).
        from governor import wall_clock_seconds
        _deadline = wall_clock_seconds(config)
        if _deadline and _deadline > 0:
            results = await asyncio.wait_for(partial_func(), timeout=_deadline)
        else:
            results = await partial_func()
        
        # Ensure results is always a list
        if not isinstance(results, list):
            results = [results]
        results = refused + results

        end_mem_mb = _get_memory_mb() # <--- Get memory after
        end_time = time.time()
        
        if start_mem_mb is not None and end_mem_mb is not None:
            mem_delta_mb = end_mem_mb - start_mem_mb # <--- Calculate delta
            peak_mem_mb = max(peak_mem_mb if peak_mem_mb else 0, end_mem_mb) # <--- Get peak memory
        logger.info(f"Memory usage: Start: {start_mem_mb} MB, End: {end_mem_mb} MB, Delta: {mem_delta_mb} MB, Peak: {peak_mem_mb} MB")

        # Process results to handle PDF bytes and downloaded artifacts
        from artifacts import ArtifactTooLarge, QuotaExceeded

        processed_results = []
        for result in results:
            try:
                processed_results.append(_serialize_crawl_result(result, is_pdf_crawl=is_pdf_crawl))
            except ArtifactTooLarge:
                raise HTTPException(413, "Artifact too large")
            except QuotaExceeded:
                raise HTTPException(507, "Artifact storage quota exceeded")
            except Exception as e:
                logger.error(f"Error processing result: {e}")
                processed_results.append({
                    "url": "unknown",
                    "success": False,
                    "error_message": str(e)
                })
            
        response = {
            "success": True,
            "results": processed_results,
            "server_processing_time_s": end_time - start_time,
            "server_memory_delta_mb": mem_delta_mb,
            "server_peak_memory_mb": peak_mem_mb
        }

        # Track request completion
        try:
            from monitor import get_monitor
            await get_monitor().track_request_end(
                request_id, success=True, pool_hit=True, status_code=200
            )
        except:
            pass

        # Add hooks information if hooks were used
        if hooks_config:
            response["hooks"] = hooks_status

        return response

    except (UntrustedConfigError, HookValidationError) as e:
        # An untrusted request body tried to set a forbidden power-field,
        # construct a disallowed type, or specify an invalid hook. Client error.
        try:
            from monitor import get_monitor
            await get_monitor().track_request_end(
                request_id, success=False, error=str(e), status_code=400
            )
        except:
            pass
        raise HTTPException(status_code=400, detail=f"Rejected request: {e}")

    except asyncio.TimeoutError:
        # Per-crawl wall-clock deadline exceeded.
        end_status = 504
        raise HTTPException(status_code=504, detail="Crawl exceeded the time limit")

    except HTTPException as e:
        # Deliberate status (e.g. 400 SSRF "URL blocked") must pass through
        # rather than be genericized to 500 by the handler below.
        end_status = e.status_code
        raise

    except Exception as e:
        logger.error(f"Crawl error: {str(e)}", exc_info=True)

        # Track request error
        try:
            from monitor import get_monitor
            await get_monitor().track_request_end(
                request_id, success=False, error=str(e), status_code=500
            )
        except:
            pass

        # Measure memory even on error if possible
        end_mem_mb_error = _get_memory_mb()
        if start_mem_mb is not None and end_mem_mb_error is not None:
            mem_delta_mb = end_mem_mb_error - start_mem_mb

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=json.dumps({ # Send structured error
                "error": str(e),
                "server_memory_delta_mb": mem_delta_mb,
                "server_peak_memory_mb": max(peak_mem_mb if peak_mem_mb else 0, end_mem_mb_error or 0)
            })
        )
    finally:
        # Every exit ends the monitor record; track_request_end ignores one
        # already ended. Without this, rejected requests stayed "active" forever.
        try:
            from monitor import get_monitor
            await get_monitor().track_request_end(
                request_id, success=False, status_code=end_status,
                error=f"request ended with HTTP {end_status}",
            )
        except Exception:
            pass
        if crawler:
            if is_pdf_crawl:
                await crawler.close()  # not pooled; release_crawler would be a no-op
            else:
                await release_crawler(crawler)

async def _prepend_results(first: List[CrawlResult], results_gen: AsyncGenerator) -> AsyncGenerator:
    for result in first:
        yield result
    async for result in results_gen:
        yield result

async def handle_stream_crawl_request(
    urls: List[str],
    browser_config: dict,
    crawler_config: dict,
    config: dict,
    hooks_config: Optional[dict] = None,
    crawler_configs: Optional[List[dict]] = None,
) -> Tuple[AsyncWebCrawler, AsyncGenerator, Optional[Dict]]:
    """Handle streaming crawl requests with optional hooks."""
    hooks_info = None
    crawler = None
    try:
        # SSRF guard: validate every seed URL's destination before fetching,
        # mirroring handle_crawl_request. The streaming path previously skipped
        # this, leaving /crawl/stream (and /crawl with stream=true) unguarded.
        # The seed check resolves DNS (blocking): run it in the egress DNS pool,
        # not on the event loop (#2423).
        from egress_broker import DNS_POOL

        urls, refused = await asyncio.get_running_loop().run_in_executor(
            DNS_POOL, _normalize_and_validate_seeds, urls
        )
        browser_config = BrowserConfig.load(
            browser_config, provenance=Provenance.UNTRUSTED
        )
        # browser_config.verbose = True # Set to False or remove for production stress testing
        browser_config.verbose = False
        from egress_broker import enforce_egress

        enforce_egress(browser_config)
        crawler_config = CrawlerRunConfig.load(
            crawler_config, provenance=Provenance.UNTRUSTED
        )
        from governor import clamp_deep_crawl, deep_crawl_limits

        clamp_deep_crawl(crawler_config, **deep_crawl_limits(config))
        crawler_config.stream = True
        config_list = (
            _load_crawler_configs(
                crawler_configs, config["crawler"]["base_config"], stream=True
            )
            if crawler_configs
            else None
        )

        # Deep crawl streaming supports exactly one start URL
        if crawler_config.deep_crawl_strategy is not None and len(urls) + len(refused) != 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Deep crawling with stream currently supports exactly one URL per request. "
                    f"Received {len(urls) + len(refused)} URLs."
                ),
            )

        from crawler_pool import get_crawler
        from crawl4ai.processors.pdf import PDFContentScrapingStrategy, PDFCrawlerStrategy
        if _needs_pdf_crawler(crawler_config, config_list):
            if hooks_config:
                # PDFCrawlerStrategy has no browser page, so hooks can't attach to it
                raise HTTPException(status_code=400, detail="Hooks are not supported with PDFContentScrapingStrategy")
            # SSRF protection: vet the PDF download URL and every redirect hop
            if isinstance(crawler_config.scraping_strategy, PDFContentScrapingStrategy):
                crawler_config.scraping_strategy.url_validator = validate_url_destination
            # Use PDFCrawlerStrategy when scraping PDFs, as headless Chromium can't render PDFs inline
            crawler = AsyncWebCrawler(crawler_strategy=PDFCrawlerStrategy())
            await crawler.start()
        else:
            crawler = await get_crawler(browser_config)

        # Scope declarative hooks to this request ({} when none were sent)
        hooks_status = _attach_declarative_hooks(hooks_config)
        if hooks_config:
            logger.info(f"Hooks attachment status for streaming: {hooks_status['status']}")
            hooks_info = {'status': hooks_status}

        # Deep crawl with single URL: use arun() which returns an async generator
        # mirroring the Python library's streaming behavior
        if crawler_config.deep_crawl_strategy is not None and len(urls) == 1:
            results_gen = await crawler.arun(
                urls[0],
                config=crawler_config,
            )
        else:
            # Default multi-URL streaming via arun_many
            dispatcher = MemoryAdaptiveDispatcher(
                memory_threshold_percent=config["crawler"]["memory_threshold_percent"],
                rate_limiter=RateLimiter(
                    base_delay=tuple(config["crawler"]["rate_limiter"]["base_delay"])
                )
            )
            results_gen = await crawler.arun_many(
                urls=urls,
                config=config_list or crawler_config,
                dispatcher=dispatcher
            )

        from governor import wall_clock_seconds
        if wall_clock_seconds(config) > 0:
            results_gen = _with_deadline(results_gen, wall_clock_seconds(config))

        if refused:
            results_gen = _prepend_results(refused, results_gen)

        return crawler, results_gen, hooks_info

    except (UntrustedConfigError, HookValidationError) as e:
        if crawler:
            await _dispose_crawler(crawler)
        raise HTTPException(status_code=400, detail=f"Rejected request: {e}")

    except HTTPException:
        # Deliberate status (e.g. 400 SSRF "URL blocked") must pass through
        # rather than be genericized to 500 by the handler below.
        if crawler:
            await _dispose_crawler(crawler)
        raise

    except Exception as e:
        # Dispose crawler on setup error (for successful streams,
        # disposal happens in stream_results finally block)
        if crawler:
            await _dispose_crawler(crawler)
        logger.error(f"Stream crawl error: {str(e)}", exc_info=True)
        # Raising HTTPException here will prevent streaming response
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(e)
        )

async def handle_crawl_job(
    redis,
    background_tasks: BackgroundTasks,
    urls: List[str],
    browser_config: Dict,
    crawler_config: Dict,
    config: Dict,
    webhook_config: Optional[Dict] = None,
    owner: Optional[str] = None,
) -> Dict:
    """
    Fire-and-forget version of handle_crawl_request.
    Creates a task in Redis, runs the heavy work in a background task,
    lets /crawl/job/{task_id} polling fetch the result.
    """
    task_id = f"crawl_{uuid4().hex[:8]}"

    # Store task data in Redis
    task_data = {
        "status": TaskStatus.PROCESSING,         # <-- keep enum values consistent
        "created_at": datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
        "url": json.dumps(urls),                 # store list as JSON string
        "result": "",
        "error": "",
    }
    if owner:
        task_data["owner"] = owner

    # Store webhook config if provided
    if webhook_config:
        task_data["webhook_config"] = json.dumps(webhook_config)

    await hset_with_ttl(redis, f"task:{task_id}", task_data, config)

    # Initialize webhook service
    webhook_service = WebhookDeliveryService(config)

    async def _runner():
        try:
            result = await handle_crawl_request(
                urls=urls,
                browser_config=browser_config,
                crawler_config=crawler_config,
                config=config,
            )
            await hset_with_ttl(redis, f"task:{task_id}", {
                "status": TaskStatus.COMPLETED,
                "result": json.dumps(result),
            }, config)

            # Send webhook notification on successful completion
            await webhook_service.notify_job_completion(
                task_id=task_id,
                task_type="crawl",
                status="completed",
                urls=urls,
                webhook_config=webhook_config,
                result=result
            )

        except Exception as exc:
            await hset_with_ttl(redis, f"task:{task_id}", {
                "status": TaskStatus.FAILED,
                "error": str(exc),
            }, config)

            # Send webhook notification on failure
            await webhook_service.notify_job_completion(
                task_id=task_id,
                task_type="crawl",
                status="failed",
                urls=urls,
                webhook_config=webhook_config,
                error=str(exc)
            )

    try:
        _enqueue_job(background_tasks, _runner, principal=owner)
    except HTTPException:
        await redis.delete(f"task:{task_id}")
        raise
    return {"task_id": task_id}
