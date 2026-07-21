import { useState } from 'react'
import {
  IconSearch, IconLayers, IconLink, IconCompass, IconCode,
  IconCheck, IconGauge, IconPlay, IconMessage, IconChevron, IconSparkle,
  IconRule,
} from './Icons'

const STEP_META = {
  start: { Icon: IconSparkle, label: 'Starting' },
  selecting_tables: { Icon: IconSearch, label: 'Selecting tables' },
  selecting_fields: { Icon: IconRule, label: 'Selecting fields' },
  exploring: { Icon: IconLayers, label: 'Exploring schema' },
  resolving_joins: { Icon: IconLink, label: 'Resolving joins' },
  planning: { Icon: IconCompass, label: 'Planning' },
  generating: { Icon: IconCode, label: 'Generating SQL' },
  validating: { Icon: IconCheck, label: 'Validating SQL' },
  estimating: { Icon: IconGauge, label: 'Estimating cost' },
  executing: { Icon: IconPlay, label: 'Executing query' },
  interpreting: { Icon: IconMessage, label: 'Summarizing' },
  progress: { Icon: IconCompass, label: 'Working' },
}

function summarize(step) {
  const { node, detail } = step
  if (!detail) return null

  switch (node) {
    case 'table_selector':
      return detail.identified_tables?.length
        ? `${detail.identified_tables.length} table(s): ${detail.identified_tables.join(', ')}`
        : 'No tables identified'
    case 'field_selector': {
      const counts = Object.values(detail.selected_fields || {}).map((c) => c.length)
      return counts.length
        ? `${counts.reduce((a, b) => a + b, 0)} field(s) across ${counts.length} table(s)`
        : 'Using full column list'
    }
    case 'tool_executor':
      return `Exploration pass ${detail.exploration_iterations}`
    case 'join_path':
      if (detail.join_path_error) return `No join path found`
      return detail.join_edges?.length
        ? `${detail.join_edges.length} join edge(s) resolved`
        : 'No join needed'
    case 'planner':
      return detail.plan ? truncate(detail.plan, 120) : null
    case 'sql_generator':
      return detail.attempt > 1 ? `Retry attempt ${detail.attempt}` : 'Query drafted'
    case 'sql_validator':
      return detail.sql_validated ? 'Passed validation' : `Invalid — ${truncate(detail.validation_error, 100)}`
    case 'cost_estimator':
      if (!detail.cost_validated) return 'Exceeded cost budget — retrying'
      return detail.cost_info
        ? `Cost ${detail.cost_info.cost_score} · ${detail.cost_info.rows_examined} rows examined`
        : null
    case 'sql_executor':
      return `${detail.row_count} row(s) in ${detail.execution_time_ms?.toFixed(1)}ms`
    case 'result_interpreter':
      return null
    default:
      return null
  }
}

function truncate(str, n) {
  if (!str) return ''
  return str.length > n ? str.slice(0, n) + '…' : str
}

function PromptDetail({ prompt }) {
  if (!prompt?.length) return null
  return (
    <details className="answer-sql step-detail-prompt">
      <summary>Prompt sent to LLM</summary>
      {prompt.map((m, i) => (
        <div className="prompt-message" key={i}>
          <div className="prompt-role">{m.role}</div>
          <pre className="step-detail-code">{m.content}</pre>
        </div>
      ))}
    </details>
  )
}

function StepDetail({ step }) {
  const { node, detail } = step
  if (!detail) return null

  let body = null

  if (node === 'planner' && detail.plan) {
    body = <pre className="step-detail-text">{detail.plan}</pre>
  } else if (node === 'sql_generator' && detail.sql_query) {
    body = <pre className="step-detail-code">{detail.sql_query}</pre>
  } else if (node === 'join_path' && detail.join_edges?.length) {
    body = (
      <ul className="step-detail-list">
        {detail.join_edges.map((e, i) => (
          <li key={i}>
            <code>{e.from_table}.{e.from_column}</code>
            <span className="join-eq"> = </span>
            <code>{e.to_table}.{e.to_column}</code>
          </li>
        ))}
      </ul>
    )
  } else if (node === 'cost_estimator' && detail.cost_info) {
    body = <pre className="step-detail-code">{JSON.stringify(detail.cost_info, null, 2)}</pre>
  } else if (node === 'table_selector' && detail.identified_tables?.length) {
    body = (
      <div className="step-detail-tags">
        {detail.identified_tables.map((t) => (
          <span className="tag" key={t}>{t}</span>
        ))}
      </div>
    )
  } else if (node === 'field_selector' && detail.selected_fields && Object.keys(detail.selected_fields).length > 0) {
    body = (
      <div className="step-detail-fields">
        {Object.entries(detail.selected_fields).map(([table, fields]) => (
          <div className="step-detail-fields-table" key={table}>
            <div className="step-detail-fields-table-name">{table}</div>
            <div className="step-detail-tags">
              {fields.map((f) => (
                <span className="tag" key={f}>{f}</span>
              ))}
            </div>
          </div>
        ))}
      </div>
    )
  } else if (!detail.prompt) {
    body = <pre className="step-detail-code">{JSON.stringify(detail, null, 2)}</pre>
  }

  return (
    <>
      {body}
      <PromptDetail prompt={detail.prompt} />
    </>
  )
}

function StepRow({ step, isLast }) {
  const [expanded, setExpanded] = useState(false)
  const meta = STEP_META[step.event] || { Icon: IconCompass, label: step.event }
  const summary = summarize(step)
  const hasDetail = step.detail && Object.keys(step.detail).length > 0
  const { Icon } = meta

  return (
    <div className={`tl-item ${isLast ? 'tl-item-last' : ''}`}>
      <div className="tl-rail">
        <span className="tl-dot"><Icon width={13} height={13} /></span>
        {!isLast && <span className="tl-line" />}
      </div>
      <div className="tl-content">
        <div
          className={`tl-header ${hasDetail ? 'clickable' : ''}`}
          onClick={() => hasDetail && setExpanded((v) => !v)}
        >
          <span className="tl-label">{meta.label}</span>
          {summary && <span className="tl-summary">{summary}</span>}
          {hasDetail && (
            <span className={`tl-toggle ${expanded ? 'tl-toggle-open' : ''}`}>
              <IconChevron width={13} height={13} />
            </span>
          )}
        </div>
        {expanded && hasDetail && (
          <div className="tl-body">
            <StepDetail step={step} />
          </div>
        )}
      </div>
    </div>
  )
}

export default function AgentSteps({ steps, running }) {
  if (!steps.length && !running) return null

  return (
    <div className="agent-timeline">
      {steps.map((step, i) => (
        <StepRow key={i} step={step} isLast={i === steps.length - 1 && !running} />
      ))}
      {running && (
        <div className="tl-item tl-item-last">
          <div className="tl-rail">
            <span className="tl-dot tl-dot-pulse" />
          </div>
          <div className="tl-content">
            <div className="tl-header">
              <span className="tl-label tl-label-pulse">Thinking…</span>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
