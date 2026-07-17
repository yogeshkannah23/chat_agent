import { useEffect, useState } from 'react'
import { useAuth } from '../AuthContext'
import {
  fetchTableDescriptions,
  fetchTableDescriptionHistory,
  fetchTableRulesHistory,
  updateTableDescription,
  updateTableEnabled,
  updateTableRules,
  generateTableDescription,
  bulkUpdateTableEnabled,
} from '../api'
import { IconDatabase, IconLogout, IconChevron, IconCheck, IconAlert, IconSearch, IconSparkle, IconRule, IconEdit, IconCode } from './Icons'
import Modal from './Modal'
import QueryExamples from './QueryExamples'

function truncatePreview(str, n) {
  if (!str) return ''
  return str.length > n ? str.slice(0, n) + '…' : str
}

function TableCard({ sid, item, onSaved, onToggled }) {
  const [descModalOpen, setDescModalOpen] = useState(false)
  const [description, setDescription] = useState(item.description || '')
  const [saving, setSaving] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [toggling, setToggling] = useState(false)
  const [error, setError] = useState(null)
  const [savedAt, setSavedAt] = useState(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [history, setHistory] = useState(null)
  const [historyLoading, setHistoryLoading] = useState(false)

  const [rulesModalOpen, setRulesModalOpen] = useState(false)
  const [rules, setRules] = useState(item.rules || '')
  const [savingRules, setSavingRules] = useState(false)
  const [rulesSavedAt, setRulesSavedAt] = useState(null)
  const [rulesHistoryOpen, setRulesHistoryOpen] = useState(false)
  const [rulesHistory, setRulesHistory] = useState(null)
  const [rulesHistoryLoading, setRulesHistoryLoading] = useState(false)
  const rulesDirty = rules !== (item.rules || '')

  const [examplesModalOpen, setExamplesModalOpen] = useState(false)

  const dirty = description !== (item.description || '')

  function openDescModal() {
    setDescription(item.description || '')
    setError(null)
    setDescModalOpen(true)
  }

  function openRulesModal() {
    setRules(item.rules || '')
    setError(null)
    setRulesModalOpen(true)
  }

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

  async function handleSaveRules() {
    if (!rules.trim() || savingRules) return
    setSavingRules(true)
    setError(null)
    try {
      const updated = await updateTableRules(sid, item.table_name, rules.trim())
      setRulesSavedAt(Date.now())
      onSaved(item.table_name, { rules: updated.rules, rules_version: updated.version })
      if (rulesHistory) setRulesHistory(null) // stale — refetch next time it's opened
    } catch (err) {
      setError(err.message)
    } finally {
      setSavingRules(false)
    }
  }

  async function toggleRulesHistory() {
    const next = !rulesHistoryOpen
    setRulesHistoryOpen(next)
    if (next && !rulesHistory) {
      setRulesHistoryLoading(true)
      try {
        setRulesHistory(await fetchTableRulesHistory(sid, item.table_name))
      } catch (err) {
        setError(err.message)
      } finally {
        setRulesHistoryLoading(false)
      }
    }
  }

  return (
    <div className={`tdesc-card ${!item.enabled ? 'tdesc-card-disabled' : ''}`}>
      <div className="tdesc-card-head">
        <code className="tdesc-name">{item.table_name}</code>
        <div className="tdesc-card-head-actions">
          <button
            className="tdesc-rules-toggle"
            onClick={() => setExamplesModalOpen(true)}
            title="Sample question/SQL examples for the SQL generator"
          >
            <IconCode width={14} height={14} />
            {item.example_count > 0 && <span className="tdesc-rules-dot tdesc-count-dot">{item.example_count}</span>}
          </button>
          <button
            className="tdesc-rules-toggle"
            onClick={openRulesModal}
            title="Rules for the planner to apply to this table"
          >
            <IconRule width={14} height={14} />
            {item.rules && <span className="tdesc-rules-dot" />}
          </button>
          <label className="tdesc-switch" title={item.enabled ? 'Included in vector search' : 'Excluded from vector search'}>
            <input type="checkbox" checked={item.enabled} disabled={toggling} onChange={handleToggle} />
            <span className="tdesc-switch-track"><span className="tdesc-switch-thumb" /></span>
          </label>
        </div>
      </div>

      {item.row_count === 0 && (
        <span className="tdesc-empty-tag">Empty table (0 rows){!item.enabled ? ' — excluded by default' : ''}</span>
      )}

      <button className="tdesc-preview" onClick={openDescModal}>
        <span className={`tdesc-preview-text ${!item.description ? 'tdesc-preview-empty' : ''}`}>
          {item.description ? truncatePreview(item.description, 160) : 'No description yet — click to add one.'}
        </span>
        <IconEdit width={13} height={13} />
      </button>

      {descModalOpen && (
        <Modal title={item.table_name} onClose={() => setDescModalOpen(false)}>
          <textarea
            className="tdesc-textarea tdesc-textarea-lg"
            rows={8}
            autoFocus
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
        </Modal>
      )}

      {rulesModalOpen && (
        <Modal title={`Rules — ${item.table_name}`} onClose={() => setRulesModalOpen(false)}>
          <textarea
            className="tdesc-textarea tdesc-textarea-lg"
            rows={8}
            autoFocus
            placeholder='Rules the planner must apply for this table, e.g. "Always filter by docstatus = 1 (exclude drafts/cancelled)."'
            value={rules}
            onChange={(e) => setRules(e.target.value)}
          />

          <div className="tdesc-actions">
            <button
              className="btn-primary tdesc-save"
              disabled={!rulesDirty || !rules.trim() || savingRules}
              onClick={handleSaveRules}
            >
              {savingRules ? 'Saving…' : 'Save rules'}
            </button>
            {item.rules_version && (
              <button className="tdesc-history-toggle" onClick={toggleRulesHistory} title="View rules history">
                v{item.rules_version}
                <IconChevron width={12} height={12} className={rulesHistoryOpen ? 'tl-toggle-open' : ''} />
              </button>
            )}
          </div>

          {!rulesDirty && rulesSavedAt && (
            <span className="tdesc-status tdesc-status-ok"><IconCheck width={13} height={13} /> Saved</span>
          )}
          {error && (
            <span className="tdesc-status tdesc-status-error"><IconAlert width={13} height={13} /> {error}</span>
          )}

          {rulesHistoryOpen && (
            <div className="tdesc-history">
              {rulesHistoryLoading && <div className="tdesc-history-empty">Loading…</div>}
              {rulesHistory && rulesHistory.length === 0 && <div className="tdesc-history-empty">No history yet.</div>}
              {rulesHistory && rulesHistory.map((h) => (
                <div className="tdesc-history-item" key={h.version}>
                  <div className="tdesc-history-meta">
                    v{h.version} · {h.updated_by || 'unknown'} · {new Date(h.updated_at).toLocaleString()}
                  </div>
                  <div className="tdesc-history-text">{h.rules}</div>
                </div>
              ))}
            </div>
          )}
        </Modal>
      )}

      {examplesModalOpen && (
        <Modal title={`Sample queries — ${item.table_name}`} onClose={() => setExamplesModalOpen(false)} wide>
          <QueryExamples
            sid={sid}
            tableName={item.table_name}
            onCountChange={(updater) => onSaved(item.table_name, { example_count: updater(item.example_count) })}
          />
        </Modal>
      )}
    </div>
  )
}

const PAGE_SIZE = 100

// null = no filter, true = only included, false = only excluded
function filterToEnabled(filter) {
  if (filter === 'enabled') return true
  if (filter === 'disabled') return false
  return undefined
}

export default function TableDescriptions({ onBack }) {
  const { auth, logout } = useAuth()
  const [items, setItems] = useState(null)
  const [total, setTotal] = useState(0)
  const [enabledCount, setEnabledCount] = useState(0)
  const [disabledCount, setDisabledCount] = useState(0)
  const [page, setPage] = useState(0)
  const [filter, setFilter] = useState('all') // 'all' | 'enabled' | 'disabled'
  const [error, setError] = useState(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [bulkBusy, setBulkBusy] = useState(false)
  const [bulkMessage, setBulkMessage] = useState(null)

  // Debounce the search box so it doesn't fire a request per keystroke.
  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(searchInput)
      setPage(0)
    }, 300)
    return () => clearTimeout(t)
  }, [searchInput])

  function reload() {
    setItems(null)
    return fetchTableDescriptions(auth.sid, { offset: page * PAGE_SIZE, limit: PAGE_SIZE, enabled: filterToEnabled(filter), search })
      .then((res) => {
        setItems(res.items)
        setTotal(res.total)
        setEnabledCount(res.enabled_count)
        setDisabledCount(res.disabled_count)
      })
      .catch((err) => setError(err.message))
  }

  useEffect(() => {
    reload()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auth.sid, page, filter, search])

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
    setEnabledCount((c) => c + (enabled ? 1 : -1))
    setDisabledCount((c) => c + (enabled ? -1 : 1))
  }

  function toggleFilter(next) {
    setFilter((current) => (current === next ? 'all' : next))
    setPage(0)
  }

  async function handleBulk(enabled) {
    if (bulkBusy) return
    setBulkBusy(true)
    setBulkMessage(null)
    setError(null)
    try {
      const res = await bulkUpdateTableEnabled(auth.sid, {
        enabled,
        enabledFilter: filterToEnabled(filter),
        search,
      })
      setBulkMessage(`${res.updated_count} table(s) ${enabled ? 'included' : 'excluded'}`)
      await reload()
    } catch (err) {
      setError(err.message)
    } finally {
      setBulkBusy(false)
    }
  }

  const filtered = items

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

        <div className="tstats-row">
          <button
            className={`tstat tstat-used tstat-clickable ${filter === 'enabled' ? 'tstat-active' : ''}`}
            onClick={() => toggleFilter('enabled')}
            title="Show only included tables"
          >
            <span className="tstat-value">{enabledCount}</span>
            <span className="tstat-label">included in vector search</span>
          </button>
          <button
            className={`tstat tstat-unused tstat-clickable ${filter === 'disabled' ? 'tstat-active' : ''}`}
            onClick={() => toggleFilter('disabled')}
            title="Show only excluded tables"
          >
            <span className="tstat-value">{disabledCount}</span>
            <span className="tstat-label">excluded from vector search</span>
          </button>
          <button
            className={`tstat tstat-total tstat-clickable ${filter === 'all' ? 'tstat-active' : ''}`}
            onClick={() => toggleFilter('all')}
            title="Show all tables"
          >
            <span className="tstat-value">{total}</span>
            <span className="tstat-label">total tables{filter !== 'all' ? ' (filtered)' : ''}</span>
          </button>
        </div>

        <div className="tdesc-toolbar">
          <div className="tdesc-search-bar">
            <IconSearch width={14} height={14} />
            <input
              type="text"
              placeholder="Search table names…"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
            />
          </div>

          <div className="tdesc-bulk-actions">
            <button className="tdesc-page-btn" disabled={bulkBusy || total === 0} onClick={() => handleBulk(true)}>
              {bulkBusy ? 'Working…' : 'Select all'}
            </button>
            <button className="tdesc-page-btn" disabled={bulkBusy || total === 0} onClick={() => handleBulk(false)}>
              {bulkBusy ? 'Working…' : 'Deselect all'}
            </button>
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

        {bulkMessage && (
          <div className="tdesc-status tdesc-status-ok"><IconCheck width={13} height={13} /> {bulkMessage}</div>
        )}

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
