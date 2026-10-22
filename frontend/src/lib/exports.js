// Keep result columns separate from row arrays: duplicate SQL aliases must survive.
export function toResultJson(result) {
  return JSON.stringify({
    columns: result.columns,
    rows: result.rows,
    row_count: result.rows.length,
    truncated: Boolean(result.truncated),
    ...(Number.isInteger(result.total_rows) ? { total_rows: result.total_rows } : {}),
  }, null, 2)
}

function downloadText(text, type, filename) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const link = document.createElement('a')
  try {
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
  } finally {
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
}

export function downloadSql(sql) {
  downloadText(sql, 'application/sql;charset=utf-8', 'query.sql')
}

export function downloadResultJson(result) {
  downloadText(toResultJson(result), 'application/json;charset=utf-8', 'result.json')
}
