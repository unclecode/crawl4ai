# proxy.monster with Crawl4AI

[proxy.monster](https://proxy.monster/?utm_source=crawl4ai) sells rotating residential, static ISP, datacenter and IPv6 proxies over HTTP(S) and SOCKS5, with country targeting and sticky sessions. Sign-up needs an e-mail address only.

These examples use the official Python SDK ([`proxy-monster`](https://pypi.org/project/proxy-monster/), standard library only) to build proxy URLs, then hand them to Crawl4AI through `ProxyConfig`.

```bash
pip install crawl4ai proxy-monster
```

| Example | What it shows |
|---|---|
| [`gateway_example.py`](gateway_example.py) | Residential gateway credentials from the dashboard: rotating IP per request, then a sticky US session |
| [`api_rotation_example.py`](api_rotation_example.py) | An API key: fetch a pool of sticky sessions in one country and rotate them with `RoundRobinProxyStrategy` |

Environment variables:

| Variable | Used by | Where to find it |
|---|---|---|
| `PM_PROXY_USER`, `PM_PROXY_PASS` | `gateway_example.py` | Dashboard → your residential service → access details |
| `PROXY_MONSTER_API_KEY`, `PM_SERVICE_ID` | `api_rotation_example.py` | Dashboard → Developers → API tokens; the id of an active gateway service |

Links: [SDK](https://github.com/proxy-monster/proxy-monster-python) · [connection guide](https://github.com/proxy-monster/docs/blob/main/docs/proxies/connection.md) · [pricing](https://proxy.monster/pricing/?utm_source=crawl4ai)
