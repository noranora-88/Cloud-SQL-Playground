import { describe, expect, it } from 'vitest'
import { toResultJson } from './exports.js'

describe('result JSON export', () => {
  it('preserves duplicate aliases, nulls, JSON values and Thai without spreadsheet escaping', () => {
    const columns = ['ชื่อ', 'ชื่อ', 'details']
    const rows = [['=ทดสอบ', null, { active: true }], ['ชัย', -5, ['a', 1]]]
    const result = { columns, rows, truncated: true, total_rows: 1200, schema: 'private', sql: 'private' }
    expect(JSON.parse(toResultJson(result))).toEqual({ columns, rows, row_count: 2, truncated: true, total_rows: 1200 })
    expect(result.rows).toEqual(rows)
  })

  it('exports an empty result and does not invent an unknown total', () => {
    expect(JSON.parse(toResultJson({ columns: ['id'], rows: [], truncated: false }))).toEqual({
      columns: ['id'], rows: [], row_count: 0, truncated: false,
    })
  })
})
