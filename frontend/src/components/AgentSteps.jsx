import { useState } from 'react'

const STEP_META = {
  start: { icon: '●', label: 'Starting' },
  selecting_tables: { icon: '🔎', label: 'Selecting tables' },
  exploring: { icon: '📚', label: 'Exploring schema' },
  resolving_joins: { icon: '🔗', label: 'Resolving joins' },
  planning: { icon: '🧭', label: 'Planning' },
  generating: { icon: '⚙️', label: 'Generating SQL' },
  validating: { icon: '✅', label: 'Validating SQL' },
  estimating: { icon: '📊', label: 'Estimating cost' },
  executing: { icon: '▶️', label: 'Executing query' },
  interpreting: { icon: '💬', label: 'Summarizing' },
  progress: { icon: '•', label: 'Working' },
}

function summarize(step) {
  const { node, detail } = step
  if (!detail) return null

  switch (node) {
    case 'table_selector':
      return detail.identified_tables?.length
        ? `Tables: ${detail.identified_tables.join(', ')}`
        : 'No tables identified'
    case 'tool_executor':
      return `Exploration pass ${detail.exploration_iterations}`
    case 'join_path':
      if (detail.join_path_error) return `No join path: ${detail.join_path_error}`
      return detail.join_edges?.length
        ? `${detail.join_edges.length} join edge(s) resolved`
        : 'No join needed'
    case 'planner':
      return detail.plan ? truncate(detail.plan, 140) : null
    case 'sql_generator':
      return detail.attempt > 1 ? `Attempt ${detail.attempt}` : 'SQL drafted'
    case 'sql_validator':
      return detail.sql_validated ? 'Valid' : `Invalid: ${truncate(detail.validation_error, 120)}`
    case 'cost_estimator':
      if (!detail.cost_validated) return 'Cost check failed — will retry'
      return detail.cost_info
        ? `Cost score ${detail.cost_info.cost_score} · ${detail.cost_info.rows_examined} rows examined`
        : null
    case 'sql_executor':
      return `${detail.row_count} row(s) in ${detail.execution_time_ms?.toFixed(1)}ms`
    case 'result_interpreter':
      return null // full summary shown as the final answer, not repeated here
    default:
      return null
  }
}

function truncate(str, n) {
  if (!str) return ''
  return str.length > n ? str.slice(0, n) + '…' : str
}

function StepDetail({ step }) {
  const { node, detail } = step
  if (!detail) return null

  if (node === 'planner' && detail.plan) {
    return <pre className="step-detail-text">{detail.plan}</pre>
  }
  if (node === 'sql_generator' && detail.sql_query) {
    return <pre className="step-detail-code">{detail.sql_query}</pre>
  }
  if (node === 'join_path' && detail.join_edges?.length) {
    return (
      <ul className="step-detail-list">
        {detail.join_edges.map((e, i) => (
          <li key={i}>
            <code>{e.from_table}.{e.from_column}</code> = <code>{e.to_table}.{e.to_column}</code>
          </li>
        ))}
      </ul>
    )
  }
  if (node === 'cost_estimator' && detail.cost_info) {
    return (
      <pre className="step-detail-code">{JSON.stringify(detail.cost_info, null, 2)}</pre>
    )
  }
  if (node === 'table_selector' && detail.identified_tables?.length) {
    return (
      <div className="step-detail-tags">
        {detail.identified_tables.map((t) => (
          <span className="tag" key={t}>{t}</span>
        ))}
      </div>
    )
  }
  return <pre className="step-detail-code">{JSON.stringify(detail, null, 2)}</pre>
}

function StepRow({ step }) {
  const [expanded, setExpanded] = useState(false)
  const meta = STEP_META[step.event] || { icon: '•', label: step.event }
  const summary = summarize(step)
  const hasDetail = step.detail && Object.keys(step.detail).length > 0

  return (
    <div className="step-row">
      <div
        className={`step-header ${hasDetail ? 'clickable' : ''}`}
        onClick={() => hasDetail && setExpanded((v) => !v)}
      >
        <span className="step-icon">{meta.icon}</span>
        <span className="step-label">{meta.label}</span>
        {summary && <span className="step-summary">{summary}</span>}
        {hasDetail && <span className="step-toggle">{expanded ? '▾' : '▸'}</span>}
      </div>
      {expanded && hasDetail && (
        <div className="step-body">
          <StepDetail step={step} />
        </div>
      )}
    </div>
  )
}

export default function AgentSteps({ steps, running }) {
  if (!steps.length) return null

  return (
    <div className="agent-steps">
      {steps.map((step, i) => (
        <StepRow key={i} step={step} />
      ))}
      {running && (
        <div className="step-row">
          <div className="step-header">
            <span className="step-icon spin">◐</span>
            <span className="step-label">Working…</span>
          </div>
        </div>
      )}
    </div>
  )
}
