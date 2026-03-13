# Stock Movement Analyzer

## Project Overview

This is a small FastAPI backend that explains major daily stock moves with nearby news and exposes two endpoints:

- `GET /analyze` builds a stock-movement analysis payload and caches the final result in SQLite.
- `POST /chat` answers a question from a cached analysis payload using one grounded OpenAI call.

The goal is evidence-based explanation, not proof of causality.

## Setup

Requirements:

- Python 3.11
- SQLite
- a news provider API key
- an OpenAI API key only if you want to use `/chat`

Create a virtual environment and install dependencies:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements.txt
```

Create a local `.env` file from `.env.example`.

## Required Env Vars

- `DATABASE_URL`
  - Default: `sqlite:///./app.db`
- `DEFAULT_MOVEMENT_THRESHOLD`
  - Default: `2.0`
- `NEWS_API_KEY`
  - Required for `/analyze`
- `NEWS_API_BASE_URL`
  - Default: `https://newsapi.org/v2`
- `OPENAI_API_KEY`
  - Required for `/chat`
- `OPENAI_MODEL`
  - Default: `gpt-4o-mini`

## How To Run

Start the API:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Health check:

```powershell
curl http://127.0.0.1:8000/health
```

## How To Test

Run the mocked test suite:

```powershell
.\.venv\Scripts\python -m pytest
```

Run the manual smoke script against a running local server:

```powershell
.\.venv\Scripts\python scripts\smoke_test.py --action all --ticker AAPL
```

The smoke script skips `/chat` gracefully when `OPENAI_API_KEY` is not set.
For the cleanest live demo, use a recent date window so the news provider can return articles reliably.

## Endpoint Overview

### `GET /health`

Simple service and DB connectivity check.

Example:

```powershell
curl http://127.0.0.1:8000/health
```

### `GET /analyze`

Builds a structured stock-move analysis payload and caches it using a request key derived from:

- `ticker`
- `start_date`
- `end_date`
- `threshold`
- `direction`

Query params:

- `ticker` required
- `start_date` optional
- `end_date` optional
- `threshold` optional, default `2.0`
- `direction` optional, one of `up`, `down`, `all`

Important behavior:

- price history is fetched from `yfinance`
- major moves use adjusted-close daily percent change
- v1 trigger is `abs(change_pct) >= threshold`
- news is fetched in a tight event window and ranked deterministically
- the final payload is cached in SQLite

Example:

```powershell
curl "http://127.0.0.1:8000/analyze?ticker=AAPL&threshold=2.0&direction=all"
```

Reviewer-friendly demo example:

```powershell
.\.venv\Scripts\python scripts\smoke_test.py --action analyze --ticker AAPL --start-date 2026-03-01 --end-date 2026-03-13 --threshold 2.1 --direction all
```

### `POST /chat`

Answers a question using only a cached analysis payload. It does not re-fetch stock prices or news.

Important behavior:

- `/analyze` must be called first
- `/chat` looks up the cache using the same request signature fields
- matching filters matter; if `start_date`, `end_date`, `threshold`, or `direction` differ, `/chat` may miss the cache and return a clean error
- the response is grounded in cached evidence only
- explanations are evidence-based, not claims of causality

Example:

```powershell
curl -X POST "http://127.0.0.1:8000/chat" ^
  -H "Content-Type: application/json" ^
  -d "{\"ticker\":\"AAPL\",\"question\":\"Why did AAPL move?\",\"threshold\":2.0,\"direction\":\"all\"}"
```

Reviewer-friendly demo example:

```powershell
.\.venv\Scripts\python scripts\smoke_test.py --action chat --ticker AAPL --start-date 2026-03-01 --end-date 2026-03-13 --threshold 2.1 --direction all --question "Why did AAPL move?"
```

## Architecture Summary

This is intentionally a small single-service backend:

- FastAPI routes
- service layer for orchestration and chat
- external clients for `yfinance`, NewsAPI, and OpenAI
- SQLite cache table for final analysis payloads only

Key implementation choices:

- no relational market/news schema
- no background jobs or queues
- no vector DB, LangChain, or agent framework
- one deterministic news ranking path
- one OpenAI call per chat request

## Assumptions

- A 30-day price window is sufficient for the assignment.
- A flat 2% daily move threshold is acceptable for a v1. But Z-Score Norm is expected in production.
- Nearby news is useful supporting evidence, even when it does not prove causality.
- Company-specific news is the primary signal; macro fallback is only used when company results are weak.
- `/chat` is a narrow Q&A layer over cached analysis, not a general assistant.

## Tradeoffs

- On-demand analysis plus cache is simpler than building persistent ingestion.
- A single news provider is simpler but coverage is weaker than multi-source aggregation.
- Deterministic keyword/date scoring is easier to explain than ML or LLM ranking.
- The cache key includes request filters, which makes behavior predictable but requires callers to send matching params to `/chat`.
- The chat endpoint uses an LLM for phrasing and evidence selection, but it is limited to cached context and post-validated references.

## Limitations

- News relevance is heuristic and can miss true drivers or include noisy articles.
- Macro explanations are intentionally shallow.
- The system does not explain intraday moves, only daily adjusted-close changes.
- Cached analyses have no TTL or freshness policy in this version.
- `/chat` can still produce conservative answers when the cached evidence is weak.
- News-provider plan limits can affect which historical windows are available in manual demos.

## What I Would Improve With More Time

- Improve article quality control.
  - I would add better duplicate filtering, source-quality filtering, and stronger handling for low-signal articles that mention the company but are unlikely to explain the move.
- Add cache freshness controls.
  - Right now cached analyses are deterministic but effectively timeless. I would add a simple freshness policy so repeated requests stay fast without silently serving stale results forever.
- Make event explanations more evidence-aware.
  - The current summaries are intentionally simple. With more time, I would improve how multiple articles are combined into one explanation and make the evidence-strength labeling more nuanced.
- Tighten error and response ergonomics.
  - I would add more explicit response models for upstream failures and no-result cases so clients can distinguish between invalid inputs, provider issues, weak evidence, and true no-news scenarios more cleanly.
- Add a secondary news-source fallback.
  - The current implementation uses one provider for simplicity. A second source would improve resilience and coverage, especially when the first provider returns sparse or noisy results.
