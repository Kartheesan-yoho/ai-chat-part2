# Task 1 — AI Chat Frontend (Streaming, UX States & Secure Config)

A standalone, zero-build HTML/CSS/JS frontend paired with a CORS-enabled FastAPI SSE streaming backend.

## Features Covered
- Message input box, session list sidebar, and message display area
- Progressive streaming response rendering using `fetch` + `ReadableStream` (SSE)
- Clear UX states: **loading**, **streaming cursor**, **error banner**, and **rate-limit (429) countdown**
- API key entered via **Settings** modal (stored in `localStorage`, **never hardcoded** in source code)
- Proper CORS configuration (`allow_origins`, `X-API-Key`, exposed `Retry-After`)
- Loads previous messages whenever a session is clicked in the sidebar

## How to Run

```bash
cd task_1_frontend
pip install -r requirements.txt
copy .env.example .env
uvicorn backend.main:app --reload --port 8000
```

Open `http://127.0.0.1:8000` in your browser.

1. Click **⚙ Settings**.
2. Enter API Base URL: `http://127.0.0.1:8000`
3. Enter API Key from your `.env` (example: `dev-alice-key`).
4. Click **Save & Connect**.

## Submission Screenshot Checklist
1. **Streamed answer** — Send a message and capture the assistant reply streaming in (with `Streaming...` badge or completed answer).
2. **Session list** — Create 2–3 sessions and show the sidebar listing them with message counts and active highlight.
3. **Error message** — Enter an invalid API key in Settings (or send > 5 messages within 60s for the 429 rate-limit banner) and capture the alert banner.
