# AgriAI Advisor (simple version)

A chatbot that answers maize farming questions from a folder of documents, using Claude Haiku.

```
knowledge_base/  (.md .txt .pdf)
      │  rag.py: read → split into chunks → embed (free, local) → search
      ▼
server.py  POST /api/chat: 6 best chunks + question → Claude Haiku → streamed answer + sources
      ▼
frontend/app/page.tsx  one chat page
```

The whole app is three files: `rag.py` (about 120 lines), `server.py` (about 80) and `frontend/app/page.tsx` (about 120).

## Setup

Needs Python 3.11+ and Node 20+.

```bash
# backend (terminal 1)
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env                 
.venv/bin/uvicorn server:app --reload --port 8000

# frontend (terminal 2)
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. The first start downloads the embedding model (about 70 MB, once) and indexes the
documents. After that it starts in a second or two.

## Adding documents

Put any `.md`, `.txt` or `.pdf` file anywhere in `knowledge_base/`. That's all: no tags, no special format.

* The server notices new, changed or deleted files on the next question. No restart needed.
* Only changed files are re-embedded. Embeddings are cached in `.cache/`. Delete that folder to start fresh.
* In markdown, each `#` heading starts a new chunk, so one heading per topic gives the best search results.
  Plain text and PDFs are split into pieces of about 200 words.
* PDFs must have real text. A scanned PDF (a photo of a page) has no text, and the server log will say it was skipped.
* Sources under each answer show the file name, plus the page number for PDFs.

## Settings you might change

| What | Where |
|---|---|
| How the bot talks, safety rules | `SYSTEM_PROMPT` in `server.py` |
| Claude model | `MODEL` in `server.py` (`claude-haiku-5-5`) |
| How many chunks go to Claude | `TOP_K` in `rag.py` (6) |
| Chunk size | `CHUNK_CHARS` in `rag.py` (1200 characters) |
| Example questions on the start screen | `EXAMPLES` in `frontend/app/page.tsx` |
| Backend address for the frontend | `NEXT_PUBLIC_API_URL` in `frontend/.env.local` (default `http://localhost:8000`) |

## Cost

Embeddings run on your own computer, so they're free. Each answer sends about 2,000 tokens to Claude Haiku and gets
about 200 back, roughly $0.0003 per answer.

## API

* `GET /api/status`: files indexed, chunk count, model, whether an API key is set.
* `POST /api/chat` with `{"question": "...", "history": [{"role": "user", "content": "..."}, ...]}`.
  It returns one JSON object per line: `{"sources": [...]}` first, then `{"text": "..."}` pieces, or `{"error": "..."}`.
