import { describe, expect, it } from 'vitest'
import { resultCount, resultSummary, statementOutcome, truncationNote } from './result.js'

const query = { command: 'SELECT', columns: ['id'], rows: [[1]], row_count: 5, total_rows: 5, truncated: false, execution_time_ms: 3.2 }

describe('resultSummary', () => {
  it('counts the rows a query returned', () => {
    expect(resultSummary(query)).toBe('SELECT · 5 แถว · 3.2 ms')
  })
  it('shows the rows a data change affected instead of "0 แถว"', () => {
    expect(resultSummary({ command: 'UPDATE', columns: [], rows: [], row_count: 0, rows_affected: 2, execution_time_ms: 1.5 }))
      .toBe('UPDATE · 2 แถวได้รับผลกระทบ · 1.5 ms')
  })
  it('gives no row count when the statement has none', () => {
    expect(resultSummary({ command: 'CREATE', columns: [], rows: [], row_count: 0, rows_affected: null, execution_time_ms: 4 }))
      .toBe('CREATE · 4 ms')
  })
  it('gives no row count when an older API omits rows_affected', () => {
    expect(resultSummary({ command: 'INSERT', columns: [], rows: [], row_count: 0, execution_time_ms: 2 })).toBe('INSERT · 2 ms')
  })
})

describe('resultCount', () => {
  it('is the number of rows for a query, the affected rows for a data change, and nothing otherwise', () => {
    expect(resultCount(query)).toBe(5)
    expect(resultCount({ columns: [], row_count: 0, rows_affected: 3 })).toBe(3)
    expect(resultCount({ columns: [], row_count: 0, rows_affected: 0 })).toBe(0)
    expect(resultCount({ columns: [], row_count: 0, rows_affected: null })).toBe(null)
    expect(resultCount({ columns: [], row_count: 0 })).toBe(null)
  })
})

describe('statementOutcome', () => {
  it('names the affected rows, including zero', () => {
    expect(statementOutcome({ rows_affected: 3 })).toBe('คำสั่งสำเร็จ · 3 แถวได้รับผลกระทบ')
    expect(statementOutcome({ rows_affected: 0 })).toBe('คำสั่งสำเร็จ · 0 แถวได้รับผลกระทบ')
  })
  it('claims nothing about rows when the count is unknown', () => {
    expect(statementOutcome({ rows_affected: null })).toBe('คำสั่งสำเร็จ')
    expect(statementOutcome({ row_count: 0 })).toBe('คำสั่งสำเร็จ')
  })
})

describe('truncationNote', () => {
  it('is empty for a complete result', () => {
    expect(truncationNote(query)).toBe('')
  })
  it('gives the total when the API knows it', () => {
    expect(truncationNote({ truncated: true, row_count: 1000, total_rows: 3000 }))
      .toBe('แสดงเฉพาะ 1000 แถวแรก จาก 3000 แถว — Export CSV มีเฉพาะแถวที่แสดง')
  })
  it('says there are more rows when the total is unknown', () => {
    expect(truncationNote({ truncated: true, row_count: 1000, total_rows: null }))
      .toBe('แสดงเฉพาะ 1000 แถวแรก ผลลัพธ์มีมากกว่านี้ — Export CSV มีเฉพาะแถวที่แสดง')
  })
})
