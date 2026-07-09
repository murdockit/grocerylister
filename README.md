# Weekly Ad Deal Aggregator

Self-hosted service that runs weekly, pulls current sale/promo prices from Kroger for
your store, uses Google Gemini to score deals against your purchase habits, emails
you a draft list for approval, and pushes approved items into your Kroger cart via
the Kroger Cart API.

## Architecture

- **FastAPI** web app (`app/`) — `/health`, approval page, Kroger OAuth callback, history.
- **APScheduler**, running in-process — fires the full pipeline weekly (`app/scheduler.py`).
- **Jobs** (`jobs/`) — `ingest.py` (Kroger deals), `score.py` (LLM scoring),
  `pipeline.py` (orchestration), `notify.py` (email), `habits.py` (learning from past
  decisions), `maintenance.py` (draft expiry).
- **SQLite** on a mounted volume (`/data/app.db`).
- All Kroger-API specifics live in `app/kroger.py` — re-verify endpoint paths against
  the live [developer.kroger.com](https://developer.kroger.com) docs before depending
  on this in production; the docs portal is a JS SPA that couldn't be crawled at
  build time, so the client was built from search-confirmed public documentation.
- All LLM-provider specifics live in `app/llm.py` (currently Google Gemini via the
  `google-genai` SDK, using structured JSON output). `jobs/score.py` only depends on
  the `LLMClient` protocol, so swapping providers later means changing `app/llm.py`
  alone.

## Quick start

```bash
cp .env.example .env
# fill in SMTP_* and NOTIFY_EMAIL at minimum to see draft emails.
# Kroger + Gemini credentials are needed for a real (non-mock) run.

docker compose up --build
```

Then, in another shell:

```bash
# find your store's Kroger locationId (needs KROGER_CLIENT_ID/SECRET in .env)
docker compose exec app python -m scripts.find_location 45202

# set KROGER_LOCATION_ID in .env to the printed value, restart, then:
docker compose exec app python -m jobs.ingest      # pulls this week's deals
docker compose exec app python -m jobs.pipeline    # full run: ingest -> score -> email
```

Visit `http://localhost:8080/health` to confirm the container is up.

### Testing without Kroger credentials

Set `MOCK_KROGER=true` in `.env`. `app/kroger.py` then serves fixture data from
`db/fixtures/mock_products.json` instead of calling the real API, and cart pushes
become no-ops. This lets you exercise the full ingest → score → draft → approve →
"cart push" flow with no Kroger developer account.

### Connecting your Kroger cart (Phase 3)

Cart pushes need a one-time interactive login: visit
`http://<host>:8080/auth/kroger/start`, log in, and the app stores a refresh token
and auto-refreshes it going forward (Kroger rotates refresh tokens on every use —
see the top of `app/kroger.py` for the details). If refresh ever fails, you'll get
an email with a link back to `/auth/kroger/start`.

## Configuration

See `.env.example` for the full list. Notable knobs:

- `MOCK_KROGER` — serve fixture data instead of calling the real Kroger API.
- `GEMINI_MODEL` — defaults to `gemini-flash-latest` (Google's auto-updating alias
  for the current GA flash-tier model). Pin to a dated model id (verify current
  names at [ai.google.dev/gemini-api/docs/models](https://ai.google.dev/gemini-api/docs/models))
  if you want a stable target instead of an auto-updating one.
- `DEAL_SCORE_THRESHOLD` / `AUTO_CHECK_THRESHOLD` — draft inclusion and
  pre-checked-on-approval-page cutoffs.
- `SCHEDULE_CRON_DAY_OF_WEEK` / `_HOUR` / `_MINUTE` — when the weekly pipeline fires.

Tune the scoring prompt without touching code by editing `prompts/scoring_prompt.md`.
Seed your household's typical shopping list by editing `seeds.yaml` (only applied on
first run — the `preferences` table is left alone after that, and grows on its own
from repeated approvals — see `jobs/habits.py`).

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Covers: deal filtering, prompt construction, structured-output JSON parsing (mocked
`LLMClient`), Kroger token refresh + rotation (mocked httpx via `respx`), and
approval-link signing/expiry.

## Non-goals (v1)

- No Walmart or other-store integration.
- No multi-user support; the approval page is protected only by signed, expiring
  tokens (5-day default), not a login.
- No checkout — items are added to the Kroger cart; you complete purchase in the
  Kroger app.
