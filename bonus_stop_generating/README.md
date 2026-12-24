# Bonus Challenge — Stop Generating Button

Adds a **Stop generating** button that cancels streaming immediately on both the frontend and backend.

## How It Works
1. While streaming, the **Send** button switches to **■ Stop generating**.
2. Clicking **■ Stop generating**:
   - Calls `abortController.abort()` on the browser `fetch` stream immediately.
   - Sends `POST /api/sessions/{session_id}/stop` to set the server-side `asyncio.Event` so token generation halts immediately (saving LLM cost).
   - Preserves the partial response in the UI and SQLite with a `"Generation stopped"` badge (`stopped: true`).

## How to Run

```bash
cd bonus_stop_generating
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --port 8001
```

Open `http://127.0.0.1:8001`, save API key `dev-alice-key` in the sidebar, send a message, and click **■ Stop generating** mid-stream.

## Run Bonus Tests

```bash
pytest -v
```
