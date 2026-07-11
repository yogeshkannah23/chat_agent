import { useState, useRef, useEffect } from 'react'
import { useAuth } from '../AuthContext'
import { streamChat } from '../api'
import AgentSteps from './AgentSteps'
import ResultsTable from './ResultsTable'

let nextId = 1

export default function Chat() {
  const { auth, logout } = useAuth()
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const scrollRef = useRef(null)
  const controllerRef = useRef(null)

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  function updateMessage(id, patch) {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, ...patch } : m))
    )
  }

  function appendStep(id, step) {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, steps: [...m.steps, step] } : m))
    )
  }

  function handleSubmit(e) {
    e.preventDefault()
    const question = input.trim()
    if (!question || busy) return

    const id = nextId++
    setMessages((prev) => [
      ...prev,
      { id, question, steps: [], running: true, error: null, answer: null },
    ])
    setInput('')
    setBusy(true)

    controllerRef.current = streamChat(
      auth.sid,
      question,
      (eventName, data) => {
        if (eventName === 'start') return
        if (eventName === 'complete') {
          updateMessage(id, {
            running: false,
            answer: data,
            error: data.error || null,
          })
          setBusy(false)
          return
        }
        if (eventName === 'error') {
          updateMessage(id, {
            running: false,
            error: data?.error || 'Something went wrong',
          })
          setBusy(false)
          return
        }
        appendStep(id, { event: eventName, ...data })
      },
      (err) => {
        updateMessage(id, { running: false, error: err.message })
        setBusy(false)
      }
    )
  }

  function handleStop() {
    controllerRef.current?.abort()
    setBusy(false)
  }

  return (
    <div className="chat-screen">
      <header className="chat-header">
        <div className="chat-header-title">ERPNext AI Reporting</div>
        <div className="chat-header-user">
          <span>{auth.fullName || auth.username}</span>
          <button className="link-button" onClick={logout}>Sign out</button>
        </div>
      </header>

      <div className="chat-body" ref={scrollRef}>
        {messages.length === 0 && (
          <div className="chat-empty">
            Ask a question about your ERPNext data — e.g. "How many active customers do we have?"
          </div>
        )}

        {messages.map((m) => (
          <div className="message-pair" key={m.id}>
            <div className="message user-message">{m.question}</div>

            <div className="message agent-message">
              <AgentSteps steps={m.steps} running={m.running} />

              {m.error && !m.running && (
                <div className="answer-error">{m.error}</div>
              )}

              {m.answer && !m.error && (
                <div className="answer">
                  <div className="answer-summary">{m.answer.summary}</div>

                  {m.answer.sql && (
                    <details className="answer-sql">
                      <summary>Generated SQL</summary>
                      <pre className="step-detail-code">{m.answer.sql}</pre>
                    </details>
                  )}

                  <ResultsTable results={m.answer.results} />

                  {m.answer.results?.length > 0 && (
                    <div className="answer-meta">
                      {m.answer.row_count} row(s) · {m.answer.execution_time_ms?.toFixed(1)}ms
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
      </div>

      <form className="chat-input-bar" onSubmit={handleSubmit}>
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question about your ERPNext data…"
          disabled={busy}
          autoFocus
        />
        {busy ? (
          <button type="button" onClick={handleStop} className="stop-button">Stop</button>
        ) : (
          <button type="submit" disabled={!input.trim()}>Send</button>
        )}
      </form>
    </div>
  )
}
