# SEO Roast Roadmap: claimcite.tidyuse.com (2026-12-14)

Verdict: Missing `404.html` turned every typo URL into an indexable HTTP 200 homepage clone, while a mashed EN+ZH `<h1>` and price-free `llms.txt` left all 12 pages unindexed (`0` Google clicks).

| # | Tier | Issue | Revenue impact | Fix | Owner | Status |
|---|---|---|---|---|---|---|
| 1 | FATAL | Catch-all HTTP 200 soft 404s on Cloudflare Pages (`/no-such-page-xyz`, `/docs/`, `/cli/` all returned homepage HTML with no `noindex`) | Typo URLs create indexable duplicate clones and waste crawl budget while all 12 real pages stay `Discovered - currently not indexed` | Ship dedicated `docs/404.html` with `noindex, follow` and return links in `scripts/build_site.py` | agent | shipped |
| 2 | REVENUE | Homepage `<h1>` concatenated English and Chinese (`Verify every citation before it ships发稿与交审前，核查每一条引用的真实性`) | Crawlers and AI search read a garbled bilingual H1 | Render clean English SSR `<h1>` with JS `data-zh-text` swap on language toggle | agent | shipped |
| 3 | REVENUE | `llms.txt` omitted all prices (`$0`/`$0.005`/`$19`/`$49`) and `/pricing/` lacked `Product`/`Offer` JSON-LD | AI assistants cannot quote claimcite's $19 Thesis Pass or $49 5-Seat Lab Pack | Sync `llms.txt` with exact pricing summary and emit `ItemList` + `Product`/`Offer` JSON-LD on `/pricing/` | agent | shipped |
| 4 | COMPOUNDING | Zero indexation and zero clean editorial referring domains; parent `tidyuse.com` did not link to `claimcite` | 0 organic impressions across 12 pages | Submit IndexNow after deploy, add cross-link from parent domain/docs, and push academic/developer community links | founder + agent | next |

## Fluff (ignore until rows above ship)
- Minor title character trims on `/pricing/` (62 chars) and `/` (62 chars).
