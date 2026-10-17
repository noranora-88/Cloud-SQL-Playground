// Text for the result of POST /api/query/execute (docs/api.md).
// rows_affected is a number only for a statement that changes rows and returns none.
const affected = (result) => (Number.isInteger(result.rows_affected) ? `${result.rows_affected} แถวได้รับผลกระทบ` : '')

// Count for the results tab badge; null when the statement has no row count.
export function resultCount(result) {
  if (result.columns?.length) return result.row_count
  return Number.isInteger(result.rows_affected) ? result.rows_affected : null
}

export function resultSummary(result) {
  const rows = result.columns?.length ? `${result.row_count} แถว` : affected(result)
  return [result.command, rows, `${result.execution_time_ms} ms`].filter(Boolean).join(' · ')
}

export function statementOutcome(result) {
  return ['คำสั่งสำเร็จ', affected(result)].filter(Boolean).join(' · ')
}

export function truncationNote(result) {
  if (!result.truncated) return ''
  const total = Number.isInteger(result.total_rows) ? `จาก ${result.total_rows} แถว` : 'ผลลัพธ์มีมากกว่านี้'
  return `แสดงเฉพาะ ${result.row_count} แถวแรก ${total} — Export CSV มีเฉพาะแถวที่แสดง`
}
