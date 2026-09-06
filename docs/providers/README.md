# Discovery providers

Each provider is a plugin behind `app/integrations/sources/base.SourceProvider`, registered with
`@register`. The **enabled set** and **per-provider config** live in the `settings` table
(`providers.enabled`, `providers.config`) and are editable from the Providers page in the UI —
adding a provider is a new file + a registry entry, no pipeline change.

Contract tests live in `backend/tests/integration/sources/` and run each provider against a
recorded fixture via `httpx.MockTransport` (no network in CI).

| key | kind | auth | robots.txt | config keys |
|---|---|---|---|---|
| `greenhouse` | ats | none (public API) | skipped | `boards: [token]` |
| `lever` | ats | none (public API) | skipped | `sites: [slug]` |
| `ashby` | ats | none (public API) | skipped | `boards: [name]` |
| `yc` | aggregator | none (static JSON) | skipped | `tags: [...]`, `batches: [...]` (optional) |
| `rss` | rss | none | **honoured** | `feeds: [{url, company, domain}]` |
| `careers_page` | careers | none | **honoured** | `pages: [{url, company, domain}]`, `overrides` |
| `vc_portfolio` | portfolio | none | **honoured** | `funds: [{key, url, extractor}]` |

ATS/aggregator providers hit documented public APIs and skip `robots.txt`; the HTML providers
honour it (ADR-024).

---

## greenhouse

- **Endpoint**: `https://boards-api.greenhouse.io/v1/boards/{token}` (company) and
  `.../boards/{token}/jobs?content=true` (jobs with HTML `content`, `location.name`, `updated_at`).
- **Config**: `{"boards": ["stripe", "ramp", ...]}` — board tokens (the slug in a
  `boards.greenhouse.io/<token>` URL).
- **Quirks**: jobs without `absolute_url` are dropped; `updated_at` is used as `posted_at`.
- **Fixture**: `greenhouse_board.json`, `greenhouse_jobs.json` (hand-authored from the API shape).

## lever

- **Endpoint**: `https://api.lever.co/v0/postings/{site}?mode=json` — array of postings with
  `text` (title), `hostedUrl`, `categories.{location,commitment,team}`, `createdAt` (ms epoch).
- **Config**: `{"sites": ["match", ...]}` — the slug in `jobs.lever.co/<site>`.
- **Quirks**: `commitment` → `employment_type`; `workplaceType == "remote"` → `is_remote`.
- **Fixture**: `lever_postings.json`.

## ashby

- **Endpoint**: `https://api.ashbyhq.com/posting-api/job-board/{name}` — `{name, jobs: [...]}`
  with `title`, `jobUrl` / `applyUrl`, `location`, `isRemote`, `employmentType`, `publishedAt`.
- **Config**: `{"boards": ["openai", ...]}` — the slug in `jobs.ashbyhq.com/<name>`.
- **Quirks**: falls back to `applyUrl` when `jobUrl` is absent.
- **Fixture**: `ashby_board.json`.

## yc

- **Endpoint**: `https://yc-oss.github.io/api/tags/{tag}.json` — the community
  [yc-oss/api](https://github.com/yc-oss/api) dataset (no auth, static).
- **Config**: `{"tags": ["artificial-intelligence", "machine-learning"], "batches": ["W24"]}` —
  `tags` selects the tag files to pull (default: a handful of AI tags); `batches` optionally
  filters the result.
- **Quirks**: yields companies only (no jobs); `Inactive` companies skipped; deduplicated by slug
  across tag files; company `tags` are mapped to our `ai_domains` vocabulary; `team_size` →
  `size_hint`.
- **Fixture**: `yc_tag.json`.

## rss

- **Endpoint**: any RSS/Atom careers feed, parsed with `feedparser`.
- **Config**: `{"feeds": [{"url": "https://x.com/jobs.rss", "company": "X", "domain": "x.com"}]}`.
- **Quirks**: one company per feed; each entry becomes a job (`title`, `link`, `summary`,
  `published`). `robots.txt` on the feed host is honoured.
- **Fixture**: `careers.rss`.

## careers_page

- **Endpoint**: a company careers page (HTML), parsed with BeautifulSoup + lxml.
- **Config**:
  ```json
  {
    "pages": [{"url": "https://acme.ai/careers", "company": "Acme", "domain": "acme.ai"}],
    "overrides": {"acme.ai": {"job_link_selector": "a.posting-title"}}
  }
  ```
- **Quirks**: without an override, anchors are matched heuristically (href looks like a job path
  *and* text contains a role word: engineer / scientist / intern / …); with
  `job_link_selector`, every matching anchor is taken verbatim. Duplicate URLs are collapsed.
  Jobs carry title + URL only (no description). Brittle by nature — per-page failure is isolated.
- **Fixture**: `careers.html`.

## vc_portfolio

- **Endpoint**: a fund's portfolio page (HTML) or a portfolio JSON API.
- **Config**:
  ```json
  {
    "funds": [
      { "key": "accel", "url": "https://www.accel.com/companies",
        "extractor": { "type": "css", "row": ".portfolio-item",
                       "name": ".portfolio-item__name", "link": "a" } },
      { "key": "somefund", "url": "https://api.somefund.com/portfolio.json",
        "extractor": { "type": "json", "path": "companies", "name": "name", "link": "url" } }
    ]
  }
  ```
- **Quirks**: yields companies only. `css` uses `row` / `name` / `link` selectors per row;
  `json` digs `path` then reads `name` / `link` keys. Empty-name rows are skipped. Per-fund
  failure is isolated. Fund configs are operator-supplied (layouts change).
- **Fixture**: `vc_portfolio.html`.
