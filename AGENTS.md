# AGENTS.md

## Repo overview

Flask web app that scrapes TikTok, Google Search, Google Maps, and Facebook (groups). Each platform is a separate package with its own scraping strategy. Output goes to `static/downloads/` as CSV or XLSX.

## Entrypoint & blueprints

- `app.py` — Flask app factory; registers blueprints at `/tiktok`, `/google`, `/facebook`, `/maps`
- `tiktok_app/routes.py` → `tiktok_blueprint`
- `google_app/routes.py` → `google_blueprint`
- `facebook_app/routes.py` → `facebook_blueprint`
- `maps_app/routes.py` → `maps_blueprint` (defined in `maps_app/__init__.py`, routes import from `.`)

The `__init__.py` for `tiktok_app`, `google_app`, `facebook_app` define a `_bp` variant but **are unused** — `app.py` imports from `*.routes` directly.

## Scraping strategies

| Platform | Tool | Approach |
|----------|------|----------|
| TikTok | Playwright + `playwright-stealth` | Calls TikTok internal search API from browser context; collects usernames by hashtag |
| Instagram | Playwright | Scrapes hashtag explore page or profile page for posts, captions, likes |
| Google Search | Playwright + `httpx` + `bs4` | Searches via Playwright, then fetches each result page with httpx for phone/email extraction |
| Google Maps | Playwright | Two-phase: collect place links, then sequential detail extraction; blocks fonts/map tiles for speed |
| Facebook | Selenium + `chromedriver-autoinstaller` | Full login flow (cookie cache → fresh login → manual fallback), then scroll group for posts |

## Setup & run

```bash
pip install -r requirements.txt
playwright install chromium
python app.py                        # dev (Flask debug on :5000)
gunicorn --bind=0.0.0.0:8000 --timeout 1200 --workers 2 app:app  # production
docker compose up --build            # Docker (port 8000)
```

## Environment

`.env` loaded by `python-dotenv`. Keys: `API_KEY`, `SEARCH_ENGINE_ID`, `REDIS_URL`, `DEBUG`, `API_KEY_TIKTOK`.

Headless flags: `FB_HEADLESS=true` (default false), `MAPS_HEADLESS=true` (default true).

## Design system

"Apple Ops" — chassis Apple, character custom (`DESIGN-apple.md`). Key tokens:
- **Primary**: Action Blue `#0066cc` (dark: `#2997ff`) — the ONLY interactive color; platform colors (TikTok pink, Instagram red, …) are identity accents only
- **Nav**: True black `#000` global nav (44px) + frosted glass sub-nav (52px) with per-platform accent line
- **Typography**: Be Vietnam Pro (display+body) + IBM Plex Mono (eyebrows/data); 56px hero, 40px h2, 17px body; `.sec-title` = h2 with h5 sizing
- **Buttons**: Pill `9999px` for primary actions, `8px` rounded for utility, `18px` for cards
- **Tiles**: Full-bleed sections alternating light/parchment/dark (80px padding); homepage dashboard on `tile-dark`
- **Atmosphere**: Grain overlay + hero glow/dot grid; motion (riseIn, stagger, hover lift, count-up, IntersectionObserver reveal)
- **Forms**: Pill-shaped inputs (44px height), thin hairline borders
- **A11y**: every page has `<main id="main">`, meta description, sequential headings (h1→h2→h3; h5 replaced by h2.sec-title). Lighthouse desktop on `/`: 100/100/100/100 (a11y/BP/SEO). Muted text tokens must keep ≥4.5:1 on `#f5f5f7` (e.g. `--ink-muted-48: #67676d`); platform badge text darkens via `color-mix(... 65%, #000)`
- **Responsive**: Breakpoints at 1440, 1068, 833, 734, 640, 419px

All templates in `templates/` use the Apple design CSS (`static/style.css`). Bootstrap removed entirely.

## New features (added 2026-06-15)

### Instagram Scraper (`/instagram`)
- New blueprint `instagram_app/`. Scrapes hashtag or profile via Playwright.
- Output: CSV.
- Requires no login for public content.

### Scheduler (`/scheduler`)
- Uses `APScheduler` (BackgroundScheduler) for cron-based recurring scrape jobs.
- Jobs stored in `scheduler_jobs.json`. CRUD via UI.
- Supports TikTok, Instagram, Google Search, Google Maps.
- Init: `init_scheduler(app)` in `app.py`.

### Tools (`/tools`)
- **Merge & Dedup**: Select multiple files, choose a dedup column, merge into one CSV.
- **JSON Export**: Download any data file as JSON via `/api/file/<filename>/json`.
- **REST API**: Full read-only API at `/api/files` and `/api/file/<filename>`.

### Real-time Progress
- `progress_tracker.py` — in-memory + JSON-persisted task progress.
- Frontend polls `/api/progress/<task_id>` every 1.5s for live status.

### API Endpoints
- `GET /api/files` — list all data files
- `GET /api/file/<filename>` — full data as JSON
- `GET /api/file/<filename>/json` — download as JSON file
- `GET /api/progress/<task_id>` — get task progress

## Important quirks

- **Tests**: pytest suite in `tests/` — covers `progress_tracker`, Flask API endpoints, and tools merge/dedup. No browser/scraping tests. Run with `python -m pytest tests -q`.
- **Testing gotcha**: `app.py` re-wraps `sys.stdout`/`sys.stderr` on import (line 6-7), which closes pytest's capture buffer. `tests/conftest.py` imports `app` once at module level and keeps references to the wrappers — do not move that import into a fixture.
- **Chrome binary detection**: Facebook Selenium module searches multiple paths then falls back to Playwright's bundled Chromium (`ms-playwright/`).
- **Facebook login**: Tries cookie cache first. If cookies fail, does full login. If login encounters checkpoint/captcha, falls back to headed mode for manual intervention (180s timeout).
- **Downloaded data is gitignored**: `static/downloads/*` and `cookies/*` (except `.gitkeep`).
- **Output format**: Google Search → XLSX (falls back to CSV if openpyxl fails). Google Maps → XLSX. TikTok → CSV. Facebook → CSV.
- **TikTok**: Uses `playwright_stealth` with a StealthConfig that disables navigator overrides.
- **Maps**: Blocks `*.woff,*.woff2,*.ttf,*.eot,*.svg` and `maps/vt/**` for speed.
- **Debug mode**: `app.run(debug=True, use_reloader=False)`.
- **Deployment**: Dockerfile runs `gunicorn` on port 8000. CI at `.github/workflows/main_web-scraping.yml` deploys to Azure Web App `Web-scraping`. Also configured for Render via `render.yaml`.
