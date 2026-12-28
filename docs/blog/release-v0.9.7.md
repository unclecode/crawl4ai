# Crawl4AI v0.9.7: Security and Bug-Fix Release

*December 2026 - 4 min read*

---

I'm releasing Crawl4AI v0.9.7. It closes six coordinated-disclosure advisories and ships more than 30 bug fixes that landed on `develop` since 0.9.6.

Three advisories reach the library. One needs no special setting: a tiny page with a huge table header could use up all the memory. The other two need an option that is off by default, `process_iframes` or `check_robots_txt`.

Three are in the Docker server: a result cache shared between API callers, and two gaps in limits we already had.

Upgrade if you use the library or self-host the Docker server.

## What's new at a glance

- **Iframe code injection**: a third-party frame could run JavaScript in the page being crawled
- **Memory and DoS limits**: table headers, robots.txt wildcards, virtual scroll, and the viewport
- **Isolation on Docker**: each API caller gets its own cached results
- **Downloads work**: PDF links are saved, slow downloads finish, and crawls no longer mix up their files
- **Configs survive `dump()` and `load()`**: deep crawl filters, scorers, and regex patterns are kept
- **Bug fixes**: markdown, BM25, the cache, sessions, user agents, and the URL seeder

## Security fixes

### JavaScript injection through `process_iframes`

**GHSA-95qg-3rhx-6rrx, CWE-94, high.** Credit: Guo Huan ([3urek4](https://github.com/3urek4)) and Jiwoo Kim (Arpe) ([arpe1618](https://github.com/arpe1618)).

With `process_iframes=True`, the crawler read each iframe's markup and pasted it into JavaScript source that ran in the parent page. Only backticks were escaped, so `${...}` inside a third-party ad, widget, or comment box ran as code in the crawled site's origin. In a signed-in crawl that code could act as the account. The markup is now passed as data, and scripts, embedded objects, and `on*` attributes are removed before it joins the page. The option is off by default.

### Memory exhaustion through a table header `colspan`

**GHSA-p67f-fww3-4q3g, CWE-770, medium.** Credit: Guo Huan ([3urek4](https://github.com/3urek4)).

Table extraction runs on every crawl by default. A header cell with a huge `colspan` made it build lists with that many entries, so a 200-byte page could use gigabytes and kill the process. An earlier fix capped body cells, but not headers. Both now stop at 1000, the HTML standard's limit.

### Uncapped `VirtualScrollConfig`

**GHSA-2w9h-3vjq-xv58, CWE-770, medium.** Credit: Aditay Kumar ([adityasunny06help-coder](https://github.com/adityasunny06help-coder)).

The 0.9.5 delay caps did not cover `VirtualScrollConfig`. A client could ask for any number of scrolls with any wait, and hold a browser page that long. Forty requests, the default number of page permits, stopped every other crawl. Untrusted bodies are now capped at 1000 scrolls and 60 seconds per wait, the scroll loop stops at `page_timeout`, and multi-URL `/crawl/stream` has the same deadline as the other endpoints.

### Result cache shared between API callers

**GHSA-jgf4-4pxj-pp2r, CWE-488, medium.** Credit: Jiwoo Kim (Arpe) ([arpe1618](https://github.com/arpe1618)), Gabriele Mossino ([chmod-600](https://github.com/chmod-600)), and Giuseppe Toscano ([0x0ff53c](https://github.com/0x0ff53c)).

0.9.6 gave each API caller its own browser context, but the result cache was still one table keyed by URL. A page one caller fetched while signed in could be read by another caller from the cache, and any caller could plant a result that others would read. Cache entries are now separate per caller. Servers with one API token, and the library used directly, are not affected.

### ReDoS through robots.txt wildcards

**GHSA-p4h7-j9m9-73gh, CWE-1333, medium.** Credit: Jost Faganel (Kolega Labs).

With `check_robots_txt=True`, each `*` in a robots.txt rule became `.*` in a regex. A rule with several wildcards against a long path made Python backtrack for minutes to hours, on the event loop, so one site could freeze a whole server. Rules are now matched in one pass, without a regex. The option is off by default, and Python 3.14 is not affected.

### Viewport cap bypass

**GHSA-gf93-vhrg-r67r, CWE-770, medium.** Credit: Sidik Amin ([agent-museng](https://github.com/agent-museng)).

The server caps the viewport at 4000 pixels, but the `viewport` dict and float sizes skipped the check, and `device_scale_factor` had no cap. A client could ask for a 100000 x 100000 page at 50x. Every form is now capped, and the scale factor is held between 0.1 and 4.

### Hardening

- `DomainFilter` reads URL hosts the way Chromium does (backslashes, octal and hex IPv4, international names), so a deep crawl cannot leave `allowed_domains` through a URL the two read differently. Credit: Yujie Xing ([xryj920](https://github.com/xryj920), Shandong University / QiAnXin Xingtu Lab).
- The dead `CloudCrawlerStrategy` in `crawl4ai/legacy` is removed. It sent crawl URLs over plain HTTP to a retired service. No release since 0.5.0 could import it. Credit: Lintsure Security Team ([lintsure](https://github.com/lintsure)).
- A `RegexExtractionStrategy` `pattern` that is not an integer is refused from untrusted bodies with 400, not a 500 error. (#2654)

## Downloads

Several download problems are fixed together. (#2731, issues #2628 and #1889)

- With `accept_downloads=True`, a link to a PDF now saves the file. Chromium used to open it in its viewer.
- A crawl waits for its downloads, up to `page_timeout`. A download that takes longer is stopped and leaves no file under its name.
- Crawls that run together, or share a session, each get their own `downloaded_files`.
- Downloads work without `downloads_path`, and with the undetected browser.

`text_mode=True` still blocks PDF files on purpose.

## Bug fixes

- **Configs**: `dump()` and `load()` keep deep crawl filter and scorer arguments. Before this, a loaded `DomainFilter` allowed every domain. (#2425, #2451, thanks @Siddharth-DWT; #2588, thanks @67-luck)
- **Sessions and pages**: the last page of a crawl is closed, expired sessions are not reused, and browser recycling no longer stalls. (#2729; #2662, #2644, thanks @the-yash-rajput)
- **Cache**: 5xx pages are not cached, and an interrupted write cannot leave an empty file. (#2763, thanks @hafezparast and @Abhiram-745; #2754, #2756, thanks @jlx1999s)
- **Markdown**: preserved tags no longer drop the rest of the page, and link titles are kept. (#2765, thanks @hafezparast; #2622, #2625, #2620, thanks @ErenAta16; #2720, thanks @GoldArowana)
- **BM25 filter**: returns the paragraph it scored, and works on Chinese, Japanese, and Korean text. (#2740; #2649, thanks @feiiiiii5)
- **Media descriptions**: capped at 500 characters. One page with 7,600 images used 1.2 GB before. (#2596, thanks @Andy34G7)
- **User agents**: the default matches the installed Chromium, and generated ones match real browsers. (#2677, thanks @Ha1baraA11; #2734, #2736; #2699, thanks @prassu017)
- **LLM providers**: an unknown provider is kept, not replaced with OpenAI. (#2732)
- **Proxies**: passwords that contain `@` work. (#2590, thanks @67-luck)
- **URL seeder**: no more 5 second wait at the end, and no hang after `max_urls`. (#2512, thanks @PiUnknown)
- **robots.txt**: rules are ranked correctly on newer Python 3.13 releases. (#2750, thanks @ankit-creates)
- **Cloud CLI**: a profile upload no longer shrinks your local profile. (#2739; #2604, thanks @adityajai119)
- **Clear warnings**: `arun()` warns about parameters it does not apply. (#2680, thanks @FaustoS88)

The full list is in the [CHANGELOG](https://github.com/unclecode/crawl4ai/blob/main/CHANGELOG.md).

## Breaking changes

**Library:** virtual scroll stops at `page_timeout`, so raise it for very long scrolls. `UserAgentGenerator.generate()` raises `ValueError` for constraints that cannot be met.

**Docker server:** untrusted bodies are capped at 1000 scrolls, 60 seconds per scroll wait, 4000 viewport pixels, and a scale factor of 4. Multi-URL `/crawl/stream` stops at `limits.wall_clock_s`. API callers no longer share cached results, and entries cached by an earlier version are not visible to callers with their own identity.

## Upgrade

```bash
pip install -U crawl4ai
crawl4ai-setup   # installs the matching browser
crawl4ai-doctor  # verify installation
```

Docker users: pull the new image once the Docker release workflow finishes.

```bash
docker pull unclecode/crawl4ai:0.9.7
```

## Acknowledgments

Thank you to Guo Huan ([3urek4](https://github.com/3urek4)), Jiwoo Kim (Arpe) ([arpe1618](https://github.com/arpe1618)), Aditay Kumar ([adityasunny06help-coder](https://github.com/adityasunny06help-coder)), Gabriele Mossino ([chmod-600](https://github.com/chmod-600)), Giuseppe Toscano ([0x0ff53c](https://github.com/0x0ff53c)), Jost Faganel (Kolega Labs), Sidik Amin ([agent-museng](https://github.com/agent-museng)), Yujie Xing ([xryj920](https://github.com/xryj920), Shandong University / QiAnXin Xingtu Lab), and the Lintsure Security Team ([lintsure](https://github.com/lintsure)) for reporting these issues privately and giving us time to fix them before disclosure. All reporters are listed in [SECURITY-CREDITS.md](https://github.com/unclecode/crawl4ai/blob/main/SECURITY-CREDITS.md).

Thanks to the community contributors behind this release: @Siddharth-DWT (#2425, #2451), @67-luck (#2588, #2590), @ErenAta16 (#2620, #2622, #2625), @hafezparast (#2763, #2765), @Abhiram-745 (#2763), @jlx1999s (#2754, #2756), @the-yash-rajput (#2644, #2662), @Andy34G7 (#2596), @FaustoS88 (#2680), @Ha1baraA11 (#2677), @prassu017 (#2699), @GoldArowana (#2720), @feiiiiii5 (#2649), @adityajai119 (#2604), @PiUnknown (#2512), and @ankit-creates (#2750).

If you find a security issue in Crawl4AI, please report it privately. See [SECURITY.md](https://github.com/unclecode/crawl4ai/blob/main/SECURITY.md).

## Support & Resources

- [Documentation](https://docs.crawl4ai.com)
- [GitHub Issues](https://github.com/unclecode/crawl4ai/issues)
- [Discord Community](https://discord.gg/jP8KfhDhyN)
