import { useEffect, useState } from 'react'
import {
  fetchQueryExamples,
  createQueryExample,
  updateQueryExample,
  updateQueryExampleEnabled,
  deleteQueryExample,
} from '../api'
import { IconCheck, IconAlert, IconTrash, IconPlus } from './Icons'

function ExampleRow({ sid, tableName, item, onChanged, onDeleted }) {
  const [question, setQuestion] = useState(item.question)
  const [sql, setSql] = useState(item.sql)
  const [saving, setSaving] = useState(false)
  const [toggling, setToggling] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [error, setError] = useState(null)
  const [savedAt, setSavedAt] = useState(null)

  const dirty = question !== item.question || sql !== item.sql

  async function handleSave() {
    if (!question.trim() || !sql.trim() || saving) return
    setSaving(true)
    setError(null)
    try {
      const updated = await updateQueryExample(sid, tableName, item.id, {
        question: question.trim(),
        sql: sql.trim(),
      })
      setSavedAt(Date.now())
      onChanged(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  async function handleToggle() {
    if (toggling) return
    setToggling(true)
    setError(null)
    try {
      const updated = await updateQueryExampleEnabled(sid, tableName, item.id, !item.enabled)
      onChanged(updated)
    } catch (err) {
      setError(err.message)
    } finally {
      setToggling(false)
    }
  }

  async function handleDelete() {
    if (deleting) return
    setDeleting(true)
    setError(null)
    try {
      await deleteQueryExample(sid, tableName, item.id)
      onDeleted(item.id)
    } catch (err) {
      setError(err.message)
      setDeleting(false)
    }
  }

  return (
    <div className={`qex-row ${!item.enabled ? 'qex-row-disabled' : ''}`}>
      <div className="qex-row-head">
        <label className="tdesc-switch" title={item.enabled ? 'Retrievable as a few-shot example' : 'Excluded from few-shot retrieval'}>
          <input type="checkbox" checked={item.enabled} disabled={toggling} onChange={handleToggle} />
          <span className="tdesc-switch-track"><span className="tdesc-switch-thumb" /></span>
        </label>
        <button className="qex-delete" onClick={handleDelete} disabled={deleting} title="Delete example">
          <IconTrash width={13} height={13} />
        </button>
      </div>

      <textarea
        className="tdesc-textarea qex-question"
        rows={2}
        placeholder="Sample question, e.g. Show total revenue for May"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
      />
      <textarea
        className="tdesc-textarea qex-sql"
        rows={3}
        placeholder="The correct SQL for it"
        value={sql}
        onChange={(e) => setSql(e.target.value)}
      />

      <div className="tdesc-actions">
        <button className="btn-primary tdesc-save" disabled={!dirty || !question.trim() || !sql.trim() || saving} onClick={handleSave}>
          {saving ? 'Saving…' : 'Save'}
        </button>
        {!dirty && savedAt && (
          <span className="tdesc-status tdesc-status-ok"><IconCheck width={13} height={13} /> Saved</span>
        )}
        {error && (
          <span className="tdesc-status tdesc-status-error"><IconAlert width={13} height={13} /> {error}</span>
        )}
      </div>
    </div>
  )
}

export default function QueryExamples({ sid, tableName, onCountChange }) {
  const [items, setItems] = useState(null)
  const [error, setError] = useState(null)
  const [newQuestion, setNewQuestion] = useState('')
  const [newSql, setNewSql] = useState('')
  const [adding, setAdding] = useState(false)

  useEffect(() => {
    fetchQueryExamples(sid, tableName)
      .then(setItems)
      .catch((err) => setError(err.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sid, tableName])

  async function handleAdd() {
    if (!newQuestion.trim() || !newSql.trim() || adding) return
    setAdding(true)
    setError(null)
    try {
      const created = await createQueryExample(sid, tableName, {
        question: newQuestion.trim(),
        sql: newSql.trim(),
      })
      setItems((prev) => [created, ...(prev || [])])
      setNewQuestion('')
      setNewSql('')
      onCountChange?.((prev) => prev + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setAdding(false)
    }
  }

  function handleChanged(updated) {
    setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)))
  }

  function handleDeleted(id) {
    setItems((prev) => prev.filter((it) => it.id !== id))
    onCountChange?.((prev) => Math.max(0, prev - 1))
  }

  return (
    <div className="qex-panel">
      <p className="tdesc-intro qex-intro">
        The closest few examples to a user's actual question are retrieved automatically as
        few-shot examples for SQL generation — no need to pick which one applies.
      </p>

      <div className="qex-add-form">
        <textarea
          className="tdesc-textarea qex-question"
          rows={2}
          placeholder="Sample question, e.g. Show total revenue for May"
          value={newQuestion}
          onChange={(e) => setNewQuestion(e.target.value)}
        />
        <textarea
          className="tdesc-textarea qex-sql"
          rows={3}
          placeholder="The correct SQL for it"
          value={newSql}
          onChange={(e) => setNewSql(e.target.value)}
        />
        <button className="btn-primary tdesc-save qex-add-btn" disabled={!newQuestion.trim() || !newSql.trim() || adding} onClick={handleAdd}>
          <IconPlus width={13} height={13} />
          {adding ? 'Adding…' : 'Add example'}
        </button>
      </div>

      {error && (
        <span className="tdesc-status tdesc-status-error"><IconAlert width={13} height={13} /> {error}</span>
      )}

      {!items && !error && <div className="tdesc-loading">Loading examples…</div>}
      {items && items.length === 0 && <div className="tdesc-history-empty">No examples yet for this table.</div>}

      {items && items.length > 0 && (
        <div className="qex-list">
          {items.map((item) => (
            <ExampleRow
              key={item.id}
              sid={sid}
              tableName={tableName}
              item={item}
              onChanged={handleChanged}
              onDeleted={handleDeleted}
            />
          ))}
        </div>
      )}
    </div>
  )
}
