'use client'
// The whole frontend: one chat page. It talks to server.py (POST /api/chat) and shows the answer as it streams.
import { useEffect, useRef, useState } from 'react'

const API = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
const EXAMPLES = ['How can I improve my soil?', 'When should I plant maize?', 'How do I store maize so it does not go mouldy?']

type Source = { source: string; text: string; score: number }
type Message = { role: 'user' | 'assistant'; content: string; sources?: Source[]; error?: string }
type Status = { files: string[]; chunks: number; model: string; api_key_set: boolean }

// Source text without markdown symbols, cut to 300 characters.
const preview = (text: string) => {
  const plain = text.replace(/[#*]/g, '').replace(/\n{2,}/g, '\n').trim()
  return plain.length > 300 ? plain.slice(0, 300) + '…' : plain
}

export default function Chat() {
  const [messages, setMessages] = useState<Message[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [status, setStatus] = useState<Status | null>(null)
  const bottom = useRef<HTMLDivElement>(null)

  useEffect(() => {
    fetch(`${API}/api/status`).then(r => r.json()).then(setStatus).catch(() => setStatus(null))
  }, [])
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])   // braces: return nothing

  // Update the last message (the answer being written) without touching the others.
  const updateLast = (change: (m: Message) => Message) =>
    setMessages(ms => [...ms.slice(0, -1), change(ms[ms.length - 1])])

  async function send(question: string) {
    question = question.trim()
    if (!question || busy) return
    // Earlier turns go along so follow-up questions make sense. Failed answers are left out.
    const history = messages.filter(m => m.content && !m.error).map(({ role, content }) => ({ role, content }))
    setMessages(ms => [...ms, { role: 'user', content: question }, { role: 'assistant', content: '' }])
    setInput('')
    setBusy(true)
    try {
      const res = await fetch(`${API}/api/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question, history }),
      })
      if (!res.ok) throw new Error(`Server error ${res.status}`)
      // The server sends one JSON object per line: {"sources": [...]}, then many {"text": "..."}, or {"error": "..."}.
      const reader = res.body!.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop()!                       // keep a half-received line for the next round
        for (const line of lines.filter(Boolean)) {
          const event = JSON.parse(line)
          if (event.sources) updateLast(m => ({ ...m, sources: event.sources }))
          if (event.text) updateLast(m => ({ ...m, content: m.content + event.text }))
          if (event.error) updateLast(m => ({ ...m, error: event.error }))
        }
      }
    } catch (e) {
      const reason = e instanceof TypeError ? `Could not reach the server at ${API}. Is it running?` : String(e)
      updateLast(m => ({ ...m, error: reason }))
    }
    setBusy(false)
  }

  return (
    <main className="page">
      <header className="header">
        <div>
          <h1>AgriAI Advisor</h1>
          <p className="status">
            {status
              ? `${status.files.length} documents · ${status.chunks} chunks · ${status.model}`
              : 'Server not reachable'}
            {status && !status.api_key_set && <span className="warn"> · no API key set</span>}
          </p>
        </div>
        {messages.length > 0 && <button className="ghost" onClick={() => setMessages([])} disabled={busy}>New chat</button>}
      </header>

      <section className="messages">
        {messages.length === 0 && (
          <div className="empty">
            <p>Ask a question about maize farming.</p>
            {EXAMPLES.map(q => <button key={q} className="chip" onClick={() => send(q)}>{q}</button>)}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role}`}>
            {m.content && <div className="bubble">{m.content}</div>}
            {m.role === 'assistant' && !m.content && !m.error && <div className="bubble thinking">Thinking…</div>}
            {m.error && <div className="bubble error">{m.error}</div>}
            {m.sources && m.sources.length > 0 && (
              <details className="sources">
                <summary>Sources ({m.sources.length})</summary>
                <ol>
                  {m.sources.map((s, j) => (
                    <li key={j}><b>{s.source}</b><p>{preview(s.text)}</p></li>
                  ))}
                </ol>
              </details>
            )}
          </div>
        ))}
        <div ref={bottom} />
      </section>

      <form className="composer" onSubmit={e => { e.preventDefault(); send(input) }}>
        <input value={input} onChange={e => setInput(e.target.value)} placeholder="Type your question…" disabled={busy} />
        <button type="submit" disabled={busy || !input.trim()}>Send</button>
      </form>
    </main>
  )
}
