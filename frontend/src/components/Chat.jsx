import { useState, useRef, useEffect } from 'react'
import { useAuth } from '../AuthContext'
import { streamChat } from '../api'
import AgentSteps from './AgentSteps'
import ResultsTable from './ResultsTable'
import { IconDatabase, IconUser, IconSparkle, IconSend, IconStop, IconLogout, IconAlert } from './Icons'

let nextId = 1

const SUGGESTIONS = [
  'How many active customers do we have?',
  'Show total revenue for this month',
  'What items are currently out of stock?',
]

export default function Chat({ onManageTables }) {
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

  function submitQuestion(question) {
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
          updateMessage(id, { running: false, answer: data, error: data.error || null })
          setBusy(false)
          return
        }
        if (eventName === 'error') {
          updateMessage(id, { running: false, error: data?.error || 'Something went wrong' })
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

  function handleSubmit(e) {
    e.preventDefault()
    submitQuestion(input.trim())
  }

  function handleStop() {
    controllerRef.current?.abort()
    setBusy(false)
  }

  const initial = (auth.fullName || auth.username || '?').trim().charAt(0).toUpperCase()

  return (
    <div className="chat-screen">
      <header className="chat-header">
        <div className="brand">
          <div className="brand-mark brand-mark-sm"><IconDatabase width={16} height={16} /></div>
          <span className="brand-name">ERPNext AI Reporting</span>
        </div>
        <div className="chat-header-user">
          {onManageTables && (
            <button className="tdesc-back" onClick={onManageTables}>Manage Tables</button>
          )}
          <div className="user-avatar">{initial}</div>
          <span className="user-name">{auth.fullName || auth.username}</span>
          <button className="icon-button" onClick={logout} title="Sign out">
            <IconLogout width={16} height={16} />
          </button>
        </div>
      </header>

      <div className="chat-body" ref={scrollRef}>
        {messages.length === 0 && (
          <div className="chat-empty">
            <div className="chat-empty-mark"><IconSparkle width={22} height={22} /></div>
            <h2>Ask anything about your ERPNext data</h2>
            <p>Questions are answered by planning a query, checking it's safe and cheap, then running it live.</p>
            <div className="suggestion-row">
              {SUGGESTIONS.map((s) => (
                <button key={s} className="suggestion-chip" onClick={() => submitQuestion(s)}>
                  {s}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m) => (
          <div className="message-pair" key={m.id}>
            <div className="message-row message-row-user">
              <div className="avatar avatar-user"><IconUser width={15} height={15} /></div>
              <div className="bubble bubble-user">{m.question}</div>
            </div>

            <div className="message-row message-row-agent">
              <div className="avatar avatar-agent"><IconSparkle width={15} height={15} /></div>
              <div className="bubble bubble-agent">
                <AgentSteps steps={m.steps} running={m.running} />

                {m.error && !m.running && (
                  <div className="answer-error">
                    <IconAlert width={15} height={15} />
                    <span>{m.error}</span>
                  </div>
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
          </div>
        ))}
      </div>

      <form className="chat-input-bar" onSubmit={handleSubmit}>
        <div className="chat-input-pill">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about your ERPNext data…"
            disabled={busy}
            autoFocus
          />
          {busy ? (
            <button type="button" onClick={handleStop} className="round-button round-button-stop" title="Stop">
              <IconStop width={15} height={15} />
            </button>
          ) : (
            <button type="submit" disabled={!input.trim()} className="round-button round-button-send" title="Send">
              <IconSend width={15} height={15} />
            </button>
          )}
        </div>
      </form>
    </div>
  )
}
