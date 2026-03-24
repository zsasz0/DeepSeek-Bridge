# DeepSeek Terminal Chat + API Server

This app now works as:
- Interactive terminal chatbot
- API server (`/health`, `/docs`, `/run-upload`)

When you start terminal mode, it shows API status and usage, then asks whether browser should be shown or hidden (default is hidden).

## How This App Works

This project automates the DeepSeek web chat flow and exposes it as:
- A terminal chat app for interactive use
- A local HTTP API you can call from your own app

High-level flow:
1. Logs in to `https://chat.deepseek.com/sign_in` using your credentials.
2. Opens the chat UI in an automated browser session.
3. Sends your query (and optional uploaded files).
4. Waits for the assistant response.
5. Returns response as terminal output or JSON API response, and saves result text to disk.

## Browser Automation: Playwright (Not Selenium)

This project uses **Playwright** for browser automation (Chromium), not Selenium.

Why Playwright here:
- More reliable modern web interaction for dynamic chat UIs.
- Built-in headless/headed support.
- Better control for file upload + input handling in one flow.

In short, the browser is your transport layer to DeepSeek chat, and this tool wraps that flow into reusable CLI/API interfaces.

## 1) Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install playwright
python -m playwright install chromium
```

## 2) Credentials

Recommended:

```bash
export DEEPSEEK_EMAIL='your-email@example.com'
export DEEPSEEK_PASSWORD='your-password'
```

If not set, terminal mode will ask for them.

## 3) Terminal chatbot mode

```bash
python deepseek_login.py
```

Startup flow:
1. Shows API status and usage lines at top.
2. Asks you to type DeepSeek email and password (no default autofill).
3. Asks browser mode: shown or hidden (default hidden).
4. Opens main menu with:
- Start server
- Stop server
- Hide/show browser
- Show API usage examples (auto-filled with entered email/password)
- Open chat
5. In chat, type `/new` for fresh chat, `exit`/`quit` to go back.

Optional:

```bash
python deepseek_login.py --mode chat --headless
python deepseek_login.py --mode chat --no-headless
```

## 4) File-upload mode (old behavior)

```bash
python deepseek_login.py --mode files --prompt-dir promot --result-dir reuslta
```

## 5) API server mode

Start server:

```bash
python api_server.py
```

Health:

```bash
curl http://127.0.0.1:8010/health
```

Full API docs (JSON):

```bash
curl http://127.0.0.1:8010/docs
```

Unified API (query required, files optional):

```bash
curl -X POST http://127.0.0.1:8010/run-upload \
  -F "email=your-email@example.com" \
  -F "password=your-password" \
  -F "headless=true" \
  -F "query=hi what s ur name"
```

With optional files:

```bash
curl -X POST http://127.0.0.1:8010/run-upload \
  -F "email=your-email@example.com" \
  -F "password=your-password" \
  -F "headless=true" \
  -F "query=summarize attached files" \
  -F "files=@promot/prompt.txt" \
  -F "files=@promot/pic.png"
```

Notes:
- Use multipart form field name `files` (can send multiple).
- `headless` defaults to `true`.

Run-upload API params:
- `email` (string form field): optional if env is set
- `password` (string form field): optional if env is set
- `query` (string form field): required
- `files` (file form field): optional, repeat to send multiple files
- `headless` (text bool): optional, default `true`
- `timeout_ms` (text int): optional, `1000..300000`, default `15000`
- `result_dir` (string): optional, default `reuslta`
- `result_file` (string): optional
- `url` (string): optional

## Why It Is Good For Chat + App Integration

- Keeps one simple endpoint (`/run-upload`) for both plain queries and file-assisted queries.
- Works locally, so you can prototype quickly without building a full browser bot yourself.
- Easy to plug into:
  - Web backends (Flask/FastAPI/Node)
  - Internal tools
  - Chat assistants that need file context

## Integration Example (Your App -> This API)

Call your local API from any service:

```bash
curl -X POST http://127.0.0.1:8010/run-upload \
  -F "email=your-email@example.com" \
  -F "password=your-password" \
  -F "query=Summarize these notes" \
  -F "files=@/path/to/notes.txt"
```

JSON response shape:

```json
{
  "ok": true,
  "result": {
    "query": "Summarize these notes",
    "response": "....",
    "output_path": "reuslta/deepseek_result_YYYYMMDD_HHMMSS.txt",
    "uploaded_files": ["notes.txt"],
    "skipped_non_utf8_files": []
  }
}
```
