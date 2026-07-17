const AUTH_STORAGE_KEY = 'erpnext_ai_reporting_auth'

export function getStoredAuth() {
  const raw = localStorage.getItem(AUTH_STORAGE_KEY)
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

export function storeAuth(auth) {
  localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(auth))
}

export function clearAuth() {
  localStorage.removeItem(AUTH_STORAGE_KEY)
}

async function parseErrorDetail(response) {
  try {
    const body = await response.json()
    return body.detail || `Request failed with status ${response.status}`
  } catch {
    return `Request failed with status ${response.status}`
  }
}

export async function login(username, password) {
  const response = await fetch('/api/v1/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function fetchTables(sid) {
  const response = await fetch('/api/v1/tables', {
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function fetchTableDescriptions(sid, { offset = 0, limit = 100, enabled, search } = {}) {
  const params = new URLSearchParams({ offset, limit })
  if (enabled !== undefined && enabled !== null) params.set('enabled', enabled)
  if (search) params.set('search', search)
  const response = await fetch(`/api/v1/table-descriptions?${params}`, {
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function bulkUpdateTableEnabled(sid, { enabled, enabledFilter, search } = {}) {
  const response = await fetch('/api/v1/table-descriptions/bulk-enabled', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({
      enabled,
      enabled_filter: enabledFilter === undefined ? null : enabledFilter,
      search: search || null,
    }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function fetchTableDescriptionHistory(sid, tableName) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/history`, {
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function updateTableDescription(sid, tableName, description) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ description }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function updateTableEnabled(sid, tableName, enabled) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/enabled`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ enabled }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function generateTableDescription(sid, tableName) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/generate`, {
    method: 'POST',
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function fetchTableRulesHistory(sid, tableName) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/rules/history`, {
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function updateTableRules(sid, tableName, rules) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/rules`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ rules }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function fetchQueryExamples(sid, tableName) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/examples`, {
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function createQueryExample(sid, tableName, { question, sql }) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/examples`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ question, sql }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function updateQueryExample(sid, tableName, exampleId, { question, sql }) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/examples/${exampleId}`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ question, sql }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function updateQueryExampleEnabled(sid, tableName, exampleId, enabled) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/examples/${exampleId}/enabled`, {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      Authorization: sid,
    },
    body: JSON.stringify({ enabled }),
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

export async function deleteQueryExample(sid, tableName, exampleId) {
  const response = await fetch(`/api/v1/table-descriptions/${encodeURIComponent(tableName)}/examples/${exampleId}`, {
    method: 'DELETE',
    headers: { Authorization: sid },
  })
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response))
  }
  return response.json()
}

/**
 * Stream a chat question via SSE. The backend's /api/v1/chat endpoint needs
 * a POST body + custom Authorization header, which the native EventSource
 * API can't do (GET-only, no custom headers) — so this hand-rolls SSE
 * parsing over a fetch() ReadableStream instead.
 *
 * onEvent(eventName, data) is called for every event as it arrives.
 * Returns a controller with .abort() to cancel the stream early.
 */
export function streamChat(sid, question, onEvent, onError) {
  const controller = new AbortController()

  ;(async () => {
    try {
      const response = await fetch('/api/v1/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: sid,
        },
        body: JSON.stringify({ question }),
        signal: controller.signal,
      })

      if (!response.ok) {
        throw new Error(await parseErrorDetail(response))
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        // sse_starlette sends CRLF line endings; normalize to LF so a
        // single '\n\n' split handles both consistently.
        buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n')

        // SSE events are separated by a blank line
        const parts = buffer.split('\n\n')
        buffer = parts.pop() // last (possibly incomplete) chunk stays buffered

        for (const part of parts) {
          if (!part.trim()) continue
          let eventName = 'message'
          let dataLines = []
          for (const line of part.split('\n')) {
            if (line.startsWith('event:')) {
              eventName = line.slice('event:'.length).trim()
            } else if (line.startsWith('data:')) {
              dataLines.push(line.slice('data:'.length).trim())
            }
          }
          const dataStr = dataLines.join('\n')
          let data = null
          try {
            data = dataStr ? JSON.parse(dataStr) : null
          } catch {
            data = dataStr
          }
          onEvent(eventName, data)
        }
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        onError(err)
      }
    }
  })()

  return controller
}
