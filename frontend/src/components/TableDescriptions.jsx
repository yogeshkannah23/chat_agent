import { useEffect, useState } from 'react'
import { useAuth } from '../AuthContext'
import {
  fetchTableDescriptions,
  fetchTableDescriptionHistory,
  updateTableDescription,
  updateTableEnabled,
  generateTableDescription,
} from '../api'
import { IconDatabase, IconLogout, IconChevron, IconCheck, IconAlert, IconSearch, IconSparkle } from './Icons'

function TableCard({ sid, item, onSaved, onToggled }) {
  const [description, setDescription] = useState(item.description || '')
  const [saving, setSaving] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [toggling, setToggling] = useState(false)
  const [error, setError] = useState(null)
  const [savedAt, setSavedAt] = useState(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [history, setHistory] = useState(null)
  const [historyLoading, setHistoryLoading] = useState(false)

  const dirty = description !== (item.description || '')

  async function handleSave() {
    if (!description.trim() || saving) return
    setSaving(true)
    setError(null)
    try {
      const updated = await updateTableDescription(sid, item.table_name, description.trim())
      setSavedAt(Date.now())
      onSaved(item.table_name, updated)
      if (history) setHistory(null) // stale — refetch next time it's opened
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  async function handleGenerate() {
    if (generating) return
    setGenerating(true)
    setError(null)
    try {
      const result = await generateTableDescription(sid, item.table_name)
      setDescription(result.description) // fills the field for review, doesn't save
    } catch (err) {
      setError(err.message)
    } finally {
      setGenerating(false)
    }
  }

  async function handleToggle() {
    if (toggling) return
    setToggling(true)
    setError(null)
    const next = !item.enabled
    try {
      await updateTableEnabled(sid, item.table_name, next)
      onToggled(item.table_name, next)
    } catch (err) {
      setError(err.message)
    } finally {
      setToggling(false)
    }
  }

  async function toggleHistory() {
    const next = !historyOpen
    setHistoryOpen(next)
    if (next && !history) {
      setHistoryLoading(true)
      try {
        setHistory(await fetchTableDescriptionHistory(sid, item.table_name))
      } catch (err) {
        setError(err.message)
      } finally {
        setHistoryLoading(false)
      }
    }
  }

  return (
    <div className={`tdesc-card ${!item.enabled ? 'tdesc-card-disabled' : ''}`}>
      <div className="tdesc-card-head">
        <code className="tdesc-name">{item.table_name}</code>
        <label className="tdesc-switch" title={item.enabled ? 'Included in vector search' : 'Excluded from vector search'}>
          <input type="checkbox" checked={item.enabled} disabled={toggling} onChange={handleToggle} />
          <span className="tdesc-switch-track"><span className="tdesc-switch-thumb" /></span>
        </label>
      </div>

      {item.row_count === 0 && (
        <span className="tdesc-empty-tag">Empty table (0 rows){!item.enabled ? ' — excluded by default' : ''}</span>
      )}

      <textarea
        className="tdesc-textarea"
        rows={3}
        placeholder="Describe what this table contains, e.g. Customer master data - name, contact details, credit limit."
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />

      <div className="tdesc-actions">
        <button
          className="btn-primary tdesc-save"
          disabled={!dirty || !description.trim() || saving}
          onClick={handleSave}
        >
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button className="tdesc-generate" disabled={generating} onClick={handleGenerate} title="Draft from the 5 most recent rows">
          <IconSparkle width={13} height={13} />
          {generating ? 'Generating…' : 'Auto-generate'}
        </button>
        {item.version && (
          <button className="tdesc-history-toggle" onClick={toggleHistory} title="View history">
            v{item.version}
            <IconChevron width={12} height={12} className={historyOpen ? 'tl-toggle-open' : ''} />
          </button>
        )}
      </div>

      {!dirty && savedAt && (
        <span className="tdesc-status tdesc-status-ok"><IconCheck width={13} height={13} /> Saved</span>
      )}
      {error && (
        <span className="tdesc-status tdesc-status-error"><IconAlert width={13} height={13} /> {error}</span>
      )}

      {historyOpen && (
        <div className="tdesc-history">
          {historyLoading && <div className="tdesc-history-empty">Loading…</div>}
          {history && history.length === 0 && <div className="tdesc-history-empty">No history yet.</div>}
          {history && history.map((h) => (
            <div className="tdesc-history-item" key={h.version}>
              <div className="tdesc-history-meta">
                v{h.version} · {h.updated_by || 'unknown'} · {new Date(h.updated_at).toLocaleString()}
              </div>
              <div className="tdesc-history-text">{h.description}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

const PAGE_SIZE = 100

export default function TableDescriptions({ onBack }) {
  const { auth, logout } = useAuth()
  const [items, setItems] = useState(null)
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(0)
  const [error, setError] = useState(null)
  const [search, setSearch] = useState('')

  useEffect(() => {
    setItems(null)
    fetchTableDescriptions(auth.sid, page * PAGE_SIZE, PAGE_SIZE)
      .then((res) => {
        setItems(res.items)
        setTotal(res.total)
      })
      .catch((err) => setError(err.message))
  }, [auth.sid, page])

  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const rangeStart = total === 0 ? 0 : page * PAGE_SIZE + 1
  const rangeEnd = Math.min(total, (page + 1) * PAGE_SIZE)

  function handleSaved(tableName, updated) {
    setItems((prev) =>
      prev.map((it) => (it.table_name === tableName ? { ...it, ...updated } : it))
    )
  }

  function handleToggled(tableName, enabled) {
    setItems((prev) =>
      prev.map((it) => (it.table_name === tableName ? { ...it, enabled } : it))
    )
  }

  const filtered = items?.filter((it) =>
    it.table_name.toLowerCase().includes(search.toLowerCase())
  )

  return (
    <div className="chat-screen">
      <header className="chat-header">
        <div className="brand">
          <div className="brand-mark brand-mark-sm"><IconDatabase width={16} height={16} /></div>
          <span className="brand-name">Manage Table Descriptions</span>
        </div>
        <div className="chat-header-user">
          <button className="tdesc-back" onClick={onBack}>Back to Chat</button>
          <button className="icon-button" onClick={logout} title="Sign out">
            <IconLogout width={16} height={16} />
          </button>
        </div>
      </header>

      <div className="chat-body tdesc-body">
        <p className="tdesc-intro">
          Descriptions are embedded and indexed for vector search, so the AI can find the
          right tables for a question before it starts exploring. Editing a description
          re-embeds only that table. Turning a table off removes it from vector search
          without touching its saved description.
        </p>

        <div className="tdesc-toolbar">
          <div className="tdesc-search-bar">
            <IconSearch width={14} height={14} />
            <input
              type="text"
              placeholder="Filter this page…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>

          <div className="tdesc-pagination">
            <span className="tdesc-pagination-count">
              {total === 0 ? 'No tables' : `${rangeStart}-${rangeEnd} of ${total}`}
            </span>
            <button
              className="tdesc-page-btn"
              disabled={page === 0}
              onClick={() => setPage((p) => Math.max(0, p - 1))}
            >
              Prev
            </button>
            <span className="tdesc-pagination-count">Page {page + 1} / {pageCount}</span>
            <button
              className="tdesc-page-btn"
              disabled={page + 1 >= pageCount}
              onClick={() => setPage((p) => Math.min(pageCount - 1, p + 1))}
            >
              Next
            </button>
          </div>
        </div>

        {error && (
          <div className="answer-error"><IconAlert width={15} height={15} /><span>{error}</span></div>
        )}

        {!items && !error && <div className="tdesc-loading">Loading tables…</div>}

        {filtered && (
          <div className="tdesc-grid">
            {filtered.map((item) => (
              <TableCard key={item.table_name} sid={auth.sid} item={item} onSaved={handleSaved} onToggled={handleToggled} />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
