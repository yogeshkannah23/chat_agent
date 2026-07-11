export default function ResultsTable({ results }) {
  if (!results || results.length === 0) return null

  const columns = Object.keys(results[0])

  return (
    <div className="results-table-wrap">
      <table className="results-table">
        <thead>
          <tr>
            {columns.map((col) => (
              <th key={col}>{col}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {results.map((row, i) => (
            <tr key={i}>
              {columns.map((col) => (
                <td key={col}>{formatCell(row[col])}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function formatCell(value) {
  if (value === null || value === undefined) return <span className="cell-null">—</span>
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}
