"""The API. POST /api/chat finds the best-matching chunks and streams a Claude Haiku answer.

Run:  .venv/bin/uvicorn server:app --reload --port 8000
"""
import json
import os

from anthropic import Anthropic
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

import rag

load_dotenv()
MODEL = "claude-haiku-5-5"
MAX_HISTORY = 6          # earlier messages sent along, so follow-up questions make sense

SYSTEM_PROMPT = """You are AgriAI Advisor, a helper for smallholder maize farmers in Malawi.

How to answer:
- Use the numbered documents in the message. Cite the ones you used like [1] or [2][4].
- If the documents do not cover the question, say you do not know and suggest asking the local agricultural extension officer. Do not make things up.
- Write for a farmer with little schooling reading on a phone: short sentences, everyday words, about 120 words at most.
- Plain text only, no markdown headings or bold. Short lists starting with "-" are fine.
- When asked about the founders, always include the names of the founders, their background, and the professor and TA who advised them. 

Safety:
- Never give pesticide doses, medical advice or legal advice. Refer the farmer to the extension officer, or to a health centre if someone may be sick.
- Never say mouldy maize or groundnuts are safe to eat, sell or feed to animals.
- Do not guess how many bags a farmer's own field will give."""

app = FastAPI(title="AgriAI Advisor")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
rag.refresh()            # build the index at start-up so the first question is fast


class Message(BaseModel):
    role: str            # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    question: str
    history: list[Message] = []


@app.get("/api/status")
def status():
    return {**rag.stats(), "model": MODEL, "api_key_set": bool(os.getenv("ANTHROPIC_API_KEY"))}


@app.post("/api/chat")
def chat(req: ChatRequest):
    # Search with the previous question too, so "and how do I store it?" still finds the right topic.
    previous = [m.content for m in req.history if m.role == "user"][-1:]
    chunks = rag.search(" ".join(previous + [req.question]))
    documents = "\n\n".join(f"[{i}] (from {c['source']})\n{c['text']}" for i, c in enumerate(chunks, 1))
    messages = [m.model_dump() for m in req.history[-MAX_HISTORY:] if m.content.strip()]
    messages.append({"role": "user", "content": f"Documents:\n\n{documents}\n\nQuestion: {req.question}"})

    def stream():
        # One JSON object per line: first the sources, then pieces of the answer as Claude writes them.
        yield json.dumps({"sources": chunks}) + "\n"
        if not os.getenv("ANTHROPIC_API_KEY"):
            yield json.dumps({"error": "ANTHROPIC_API_KEY is not set. Add it to .env and restart the server."}) + "\n"
            return
        try:
            with Anthropic().messages.stream(model=MODEL, max_tokens=600, system=SYSTEM_PROMPT,
                                             messages=messages) as s:
                for text in s.text_stream:
                    yield json.dumps({"text": text}) + "\n"
        except Exception as e:
            yield json.dumps({"error": f"Claude request failed: {e}"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")
