# 5-Minute Demo Script, Interview Q&A & PR Checklist

## 5-Minute Demo Script

| Time | Step | What to Show |
|---|---|---|
| **0:00 – 0:45** | Intro & Config | Briefly explain architecture (FastAPI + SQLite + SSE). Open UI → **Settings** → show API key is NOT hardcoded in source code. |
| **0:45 – 1:30** | New Session | Click **+ New Chat** to call `POST /api/sessions`. Highlight the new entry in the sidebar. |
| **1:30 – 2:30** | Streaming Answer | Send a prompt and watch tokens appear progressively over SSE (`POST /api/sessions/{id}/chat/stream`). Point out the `Streaming...` status badge and cursor. |
| **2:30 – 3:15** | History Reload | Create a second session, send a quick message, then click back to the first session. Refresh the browser and reopen the session to prove messages persisted in SQLite (`GET /api/sessions/{id}/messages`). |
| **3:15 – 4:15** | Rate Limit | Rapidly send requests beyond `RATE_LIMIT_MAX_REQUESTS` (5/min). Show the HTTP `429` warning banner with the `Retry-After` countdown and disabled Send button. |
| **4:15 – 5:00** | Usage Report | Hit `GET /api/usage` (via Swagger `/docs` or curl with `X-API-Key`) to display `total_sessions`, `total_messages`, `total_tokens`, and `estimated_cost_usd`. |

---

## Prepared Interview Answers

### 1. "What if the LLM is down?"
- **Timeouts & Retries with Backoff:** Configure explicit request timeouts and retry transient `429`/`5xx` errors with exponential backoff and jitter (capped at 2–3 attempts so we don't stall users).
- **Circuit Breaker:** If the provider fails repeatedly within a short window, fail fast instead of piling up queued requests and exhausting worker threads.
- **Fallback Provider / Model:** Route traffic to a secondary provider (e.g., Azure OpenAI, Anthropic, or a smaller local model) or return a clear degraded-mode message while keeping chat history intact.
- **Graceful UX:** Stream a structured SSE `{ "type": "error", "detail": "..." }` event so the frontend stops the spinner, preserves the user's message, and shows a clear retry message rather than crashing or hanging.
- **Observability:** Log error rates, latency, and provider status codes; alert when failure rate crosses a threshold; expose `/api/health` for uptime checks.

### 2. "How do you control cost?"
- **Model Routing (Tiering):** Use smaller, cheaper models (e.g., `gpt-4o-mini`) for routine queries and reserve larger reasoning models only for complex tasks.
- **Token Budgets & Truncation:** Cap `max_tokens` per reply and keep only a rolling window (or summarized version) of conversation history instead of resending unbounded transcripts.
- **Per-User Rate Limiting & Quotas:** Enforce sliding-window rate limits (like our `429` middleware) and daily/monthly token budgets per API key or tenant.
- **Prompt & Response Caching:** Cache identical/FAQ prompts (exact or semantic cache) and reuse system prompt prefixes where providers support prompt caching.
- **Streaming + Stop Generating:** Let users cancel long replies mid-stream (Bonus Challenge) so we stop paying for unwanted completion tokens immediately.
- **Usage Tracking & Alerts:** Track `total_tokens` and `estimated_cost_usd` per user via `/api/usage`, review top spenders, and trigger budget alerts before hitting hard caps.

---

## Pull Request Description Template

```markdown
## Summary
- Added Task 2 modular FastAPI backend, comprehensive pytest suite (>= 80% coverage), README, `.env.example`, and 5-minute demo guide.

## Tests Covered
- API key authentication (missing, invalid, valid keys)
- Session isolation across users (list, read messages, stream, delete)
- Sliding-window rate limiting (429 + `Retry-After` + window reset)
- Mocked SSE streaming reply + DB persistence
- Usage reporting & error handling (404, 422, LLM exception during stream)

## How to Verify
```bash
pytest
```
```
