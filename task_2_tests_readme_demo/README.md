# Task 2 — AI Chat Application (Tests, README, PR & Demo)

Complete FastAPI + SQLite streaming AI chat backend with comprehensive automated tests (≥ 80% coverage), environment configuration, architecture docs, and demo/interview preparation.

## Architecture

```mermaid
flowchart LR
    UI["Web Frontend (HTML/JS)"] -->|"X-API-Key + CORS"| API["FastAPI Server"]
    API --> AUTH["API Key Auth"]
    API --> RL["Sliding-Window Rate Limiter"]
    API --> DB["SQLite (Sessions & Messages)"]
    API --> LLM["LLM Streaming Provider (SSE)"]
    LLM -->|"data: {type: token}"| UI
```

### Key Components
- `app/config.py` — Loads environment variables from `.env` (API keys, CORS origins, rate limits, DB path).
- `app/auth.py` — Authenticates requests via `X-API-Key` header and resolves `user_id`.
- `app/rate_limiter.py` — Per-user sliding-window rate limiter returning `429 Too Many Requests` with `Retry-After`.
- `app/database.py` — SQLite schema and connection management with foreign keys enabled.
- `app/llm.py` — Async streaming generator emitting progressive token chunks (easily mocked in tests).
- `app/main.py` — REST + SSE endpoints, CORS middleware, error handling, and usage reporting.

## Setup

```bash
cd task_2_tests_readme_demo
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
copy .env.example .env
```

### `.env.example` Reference

| Variable | Description | Example |
|---|---|---|
| `APP_NAME` | FastAPI title | `AI Chat Application (Part 2)` |
| `DATABASE_URL` | SQLite DB path | `sqlite:///./task2_chat.db` |
| `APP_API_KEYS` | Comma-separated `key:user_id` pairs | `dev-alice-key:alice,dev-bob-key:bob` |
| `CORS_ORIGINS` | Allowed browser origins | `http://localhost:8000,http://127.0.0.1:8000` |
| `RATE_LIMIT_MAX_REQUESTS` | Max chat requests per window | `5` |
| `RATE_LIMIT_WINDOW_SECONDS` | Sliding window duration (seconds) | `60` |
| `OPENAI_API_KEY` | Optional real provider key | *(blank uses mock stream)* |
| `COST_PER_1K_TOKENS_USD` | Cost estimator multiplier | `0.002` |

## Run Commands

```bash
# Start the API server (and frontend if present)
uvicorn app.main:app --reload --port 8000

# Run full test suite with coverage report (enforces >= 80%)
pytest
```

## API List

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| `GET` | `/api/health` | No | Service health check |
| `GET` | `/api/sessions` | `X-API-Key` | List sessions belonging to the authenticated user |
| `POST` | `/api/sessions` | `X-API-Key` | Create a new chat session |
| `GET` | `/api/sessions/{session_id}/messages` | `X-API-Key` | Load ordered message history for an owned session |
| `DELETE` | `/api/sessions/{session_id}` | `X-API-Key` | Delete an owned session and its messages |
| `POST` | `/api/sessions/{session_id}/chat/stream` | `X-API-Key` | Stream assistant reply via SSE (`token`, `done`, `error` events) |
| `GET` | `/api/usage` | `X-API-Key` | Return session count, message count, token usage, and estimated cost |

## Pull Request Workflow

1. Create a feature branch: `git checkout -b feat/part2-tests-and-docs`
2. Run tests and verify ≥ 80% coverage: `pytest`
3. Commit and push: `git add . && git commit -m "Add Part 2 tests, README, and demo guide" && git push -u origin feat/part2-tests-and-docs`
4. Open a Pull Request on GitHub using the PR checklist in [DEMO_AND_QA.md](./DEMO_AND_QA.md).
5. Address review comments and merge into `main`.

## Demo & Interview Q&A
See [DEMO_AND_QA.md](./DEMO_AND_QA.md) for the complete 5-minute demo script and prepared answers for:
- *"What if the LLM is down?"*
- *"How do you control cost?"*
