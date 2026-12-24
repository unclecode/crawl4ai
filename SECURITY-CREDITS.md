# Security Credits

We thank the following security researchers for their responsible disclosure:

| Researcher | Contact | Vulnerability | Date Reported |
|---|---|---|---|
| Song Binglin (q1uf3ng) | q1uf3ng@proton.me | AST sandbox escape via gi_frame.f_back chain (CVSS 9.8) | 2026-03-29 |
| Jeongbean Jeon | wjswjdqls7@gmail.com | File write, SSRF, monitor auth bypass, stored XSS | 2026-04-13 |
| wulonchia | wulonchia@gmail.com | File write via output_path (independent report) | 2026-04-13 |
| by111 (August829) | GitHub: [August829](https://github.com/August829) | Hardcoded JWT secret, eval in /config/dump, /execute_js, hook sandbox escape | 2026-04-14 |
| secsys_codex | secsys_codex@163.com | SSRF via /md, /crawl, /llm endpoints (URL destination validation) | 2026-04-18 |
| Velayutham Selvaraj | [LinkedIn](https://www.linkedin.com/in/velayuthamselvaraj) | SSRF via missing host validation in validate_url_scheme (independent report) | 2026-05-06 |
| IcySun & Yashon | icysun@qq.com, liyaoyin@qq.com | SSRF, file write via output_path, missing auth by default, hook sandbox bypass via asyncio (independent report) | 2026-05-15 |
| Geo ([geo-chen](https://github.com/geo-chen)) | cve@sageby.com | LLM API key exfiltration via unvalidated base_url (0.8.8) | 2026-06-02 |
| Geo ([geo-chen](https://github.com/geo-chen)) | cve@sageby.com | SSRF via proxy_config.server bypassing the SSRF check (0.8.9) | 2026-06-04 |
| Y4tacker | y4tacker@gmail.com | Download path traversal -> file write; Chromium launch-arg injection via extra_args (0.9.0) | 2026-06-18 |
| KOH Jun Sheng ([seankohjs](https://github.com/seankohjs)) | jskoh.2023@scis.smu.edu.sg | SSRF on the streaming crawl path /crawl/stream (0.9.0) | 2026-06-18 |
| UDU_RisePho | GitHub: [hoanggxyuuki](https://github.com/hoanggxyuuki) | Chromium launch-flag RCE class via extra_args (0.9.0) | 2026-06-18 |
| Y4tacker | GitHub: [Y4tacker](https://github.com/Y4tacker) | Hook system exec() sandbox escape (MRO chain RCE), Chromium launch-arg injection (--utility-cmd-prefix RCE), HTTP crawler path traversal arbitrary file write | 2026-07-09 |
| Rafael | GitHub: [rafaelfiguereod-stack](https://github.com/rafaelfiguereod-stack) | Reported SSRF, LLM key exfiltration, and auth gaps (already fixed / not exploitable in current code) | 2026-07-09 |
| Zhixi "Jace" Sun | GitHub: [manus-use](https://github.com/manus-use) | Arbitrary file write via unconfined PDFContentScrapingStrategy image-write fields in untrusted config bodies (0.9.3) | 2026-08-24 |
| Nguyen Tran Thanh Lam | GitHub: [c240030](https://github.com/c240030) | SSRF via PDF download redirects, DoS via unbounded PDF size and page count, XSS via unescaped PDF text in cleaned_html (0.9.3) | 2026-07-27 |
| e1codes | GitHub: [e1codes](https://github.com/e1codes) | DOM-based XSS in the Docker Playground leading to operator API-token theft (0.9.3) | 2026-07-24 |
| x0root | GitHub: [x0root](https://github.com/x0root) | SSRF in the hosted service at stage.crawl4ai.com | 2026-09-02 |
| arpe1618 | GitHub: [arpe1618](https://github.com/arpe1618) | Blind SSRF via the robots.txt fetch in RobotsParser.can_fetch bypassing the Docker egress controls (0.9.4) | 2026-09-04 |
| Ibrahim AlJaafreh - Cystack RedTeam | [LinkedIn](https://www.linkedin.com/in/ibrahim-aljaafreh-glitch/), [cystack.ps](https://cystack.ps) | SSRF with response disclosure via link_preview_config through the URL seeder (0.9.4) | 2026-09-04 |
| Adam Jordan | GitHub: [adamyordan](https://github.com/adamyordan) | Untrusted-config gate bypass via dict-wrapper laundering, leaking server env vars (0.9.4) | 2026-09-08 |
| arpe1618 | GitHub: [arpe1618](https://github.com/arpe1618) | Blind SSRF via the CacheValidator freshness check bypassing the Docker egress proxy (0.9.5) | 2026-09-29 |
| Zhixi "Jace" Sun | GitHub: [manus-use](https://github.com/manus-use) | Page JavaScript injection via css_selector and wait_for, HuggingFace model choice via CosineStrategy.model_name, and ReDoS via untrusted regex patterns on the Docker server (0.9.5) | 2026-10-01 |
| Chunyi Liu | GitHub: [liuchunyi-buaa](https://github.com/liuchunyi-buaa) | SQL injection in the docs marketplace backend, DOM XSS in the LinkedIn graph view example, unbounded delay fields in untrusted config bodies, and Docker hardening gaps (header-name validation, DomainFilter host parsing, silent guard failures) (0.9.5) | 2026-09-21 |
| Julian Godfrey | Email report | Chromium launched with --ignore-certificate-errors so TLS verification was off, and the Chromium sandbox opt-in had no effect (0.9.5) | 2026-10-04 |
| Siyang Wu | GitHub: [LeoWSY-hashblue](https://github.com/LeoWSY-hashblue) | Unclamped PDFContentScrapingStrategy batch_size and max_redirects in untrusted config bodies, and ReDoS via untrusted regex patterns (independent report) (0.9.6) | 2026-10-06 |
| Zachariah Mithani | GitHub: [zachariah-mithani](https://github.com/zachariah-mithani) | SSRF via URL userinfo in the TLS certificate fetch (fetch_ssl_certificate) bypassing the Docker egress check (0.9.6) | 2026-10-15 |
| arpe1618 | GitHub: [arpe1618](https://github.com/arpe1618) | Browser context (cookies, storage, service workers) shared between API callers on the Docker server (0.9.6) | 2026-10-19 |
| Vijhn Austin | GitHub: [VijhnAustin](https://github.com/VijhnAustin) | ReDoS gate bypass via list-form schema field type, an incomplete fix of GHSA-j843 (0.9.6) | 2026-10-25 |
| Daniel Ruf | GitHub: [weaverant](https://github.com/weaverant) | Vulnerable Brotli decoder (CVE-2026-111497) in the brotli dependency range and in the Node.js bundled with the Playwright and patchright drivers in the Docker image (0.9.6) | 2026-10-25 |
| Soham | Email report | Memory exhaustion on the Docker server via unchecked DefaultMarkdownGenerator options reaching html2text internal state (0.9.6) | 2026-11-02 |
| Ugur Celik | GitHub: [ucsurf](https://github.com/ucsurf) | Unbounded sitemap index following in AsyncUrlSeeder and DomainMapper (cycles, nesting, gzip bombs) (0.9.6) | 2026-11-10 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | TLS certificate fetch blocking the Docker server's event loop (0.9.6) | 2026-11-17 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | Unbounded screenshot_wait_for holding every browser page on the Docker server (0.9.6) | 2026-11-17 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | Declarative hooks kept on the pooled crawler, request-size limit skipping chunked bodies, and rejected requests left in the active-request monitor on the Docker server (0.9.6) | 2026-11-17 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | Request body-size limit skipped for chunked bodies on the Docker server (0.9.6) | 2026-11-17 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | Declarative hooks kept on the pooled crawler and run on later callers' crawls on the Docker server (0.9.6) | 2026-11-17 |
| TheCyberMessi | GitHub: [TheCyberMessi](https://github.com/TheCyberMessi) | Rejected requests kept in the Docker server's active-request monitor (0.9.6) | 2026-11-17 |
| Lintsure Security Team | GitHub: [lintsure](https://github.com/lintsure) | Legacy CloudCrawlerStrategy sending crawl URLs over plain HTTP to a retired endpoint (0.9.7) | 2026-11-23 |
| Guo Huan | GitHub: [3urek4](https://github.com/3urek4) | Cross-origin iframe content run as JavaScript in the parent page by process_iframes, and unbounded table header colspan exhausting memory under the default config (0.9.7) | 2026-12-01 |
| Aditay Kumar | GitHub: [adityasunny06help-coder](https://github.com/adityasunny06help-coder) | Uncapped VirtualScrollConfig holding browser pages on the Docker server, and no wall-clock deadline on multi-URL /crawl/stream (0.9.7) | 2026-12-01 |
| Jiwoo Kim (Arpe) | GitHub: [arpe1618](https://github.com/arpe1618) | Event-handler path and signed-in account takeover through process_iframes, and the result cache shared across API principals on the Docker server (0.9.7) | 2026-12-03 |
| Gabriele Mossino, Giuseppe Toscano | GitHub: [chmod-600](https://github.com/chmod-600), [0x0ff53c](https://github.com/0x0ff53c) | Result cache shared across API principals on the Docker server, letting one principal poison extraction results served to others (0.9.7) | 2026-12-12 |
| Jost Faganel | Kolega Labs | robots.txt wildcard rules blocking the crawler through regex backtracking (0.9.7) | 2026-12-21 |
| Sidik Amin | GitHub: [agent-museng](https://github.com/agent-museng) | Viewport cap bypass through the viewport dict and float sizes, and unbounded device_scale_factor, on the Docker server (0.9.7) | 2026-12-22 |
| Yujie Xing | GitHub: [xryj920](https://github.com/xryj920) (School of Cyber Science and Technology, Shandong University / QiAnXin Xingtu Lab) | DomainFilter reading URL hosts differently from Chromium (backslash, IPv4 forms, IDNA), letting deep crawls leave allowed_domains (0.9.7) | 2026-12-24 |
