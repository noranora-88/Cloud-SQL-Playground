import { describe, it, expect } from 'vitest'
import { judge, getExpectedForExercise } from './judge.js'

describe('judge result comparator', () => {
  it('rejects duplicate columns instead of silently discarding them', () => {
    expect(judge({ columns: ['id', 'name', 'name'], rows: [[1, 'Anan', 'wrong']] },
      { columns: ['id', 'name'], rows: [[1, 'Anan']] }).status).toBe('incorrect')
  })

  it('never applies mock answers to real dataset exercises', () => {
    expect(getExpectedForExercise('school-01', { mock: false })).toBeNull()
  })

  it('does not approve a truncated result', () => {
    expect(judge({ columns: ['id'], rows: [[1]], truncated: true },
      { columns: ['id'], rows: [[1]] }).status).toBe('incorrect')
  })
  it('returns idle when there is no query result yet', () => {
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja']] }
    expect(judge(null, expected)).toEqual({ status: 'idle', message: '' })
    expect(judge(undefined, expected)).toEqual({ status: 'idle', message: '' })
  })

  it('detects runtime/syntax errors in query execution', () => {
    const actual = { status: 'error', error: 'syntax error at or near "SELCT"' }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan']] }
    const result = judge(actual, expected)
    expect(result.status).toBe('error')
    expect(result.message).toContain('คำสั่งมีข้อผิดพลาด')
    expect(result.details).toContain('SELCT')
  })

  it('detects missing columns', () => {
    const actual = { status: 'success', columns: ['id'], rows: [[1]] }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan']] }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('คอลัมน์ไม่ครบ')
    expect(result.details).toContain('name')
  })

  it('detects extra unnecessary columns', () => {
    const actual = { status: 'success', columns: ['id', 'name', 'extra_col'], rows: [[1, 'Anan', 'foo']] }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan']] }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('คอลัมน์เกิน')
    expect(result.details).toContain('extra_col')
  })

  it('detects row count mismatch (too few rows)', () => {
    const actual = { status: 'success', columns: ['id', 'name'], rows: [[1, 'Anan']] }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja']] }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('จำนวนแถวไม่ตรง')
    expect(result.details).toContain('คาดหวัง 2 แถว แต่ได้รับ 1 แถว')
  })

  it('detects row count mismatch (too many rows)', () => {
    const actual = { status: 'success', columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja'], [3, 'Chai']] }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja']] }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('จำนวนแถวไม่ตรง')
    expect(result.details).toContain('คาดหวัง 2 แถว แต่ได้รับ 3 แถว')
  })

  it('detects wrong row values when order is required', () => {
    const actual = { status: 'success', columns: ['id', 'name'], rows: [[2, 'Benja'], [1, 'Anan']] }
    const expected = { columns: ['id', 'name'], rows: [[1, 'Anan'], [2, 'Benja']], requireOrder: true }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('ข้อมูลแถวไม่ตรง')
    expect(result.details).toContain('แถวที่ 1')
  })

  it('approves correct result with case-insensitive columns and numeric string equality', () => {
    const actual = {
      status: 'success',
      columns: ['ID', 'Name', 'Score'],
      rows: [
        ['1', 'Anan', '3.50'],
        ['2', 'Benja', null],
      ],
    }
    const expected = {
      columns: ['id', 'name', 'score'],
      rows: [
        [1, 'Anan', 3.5],
        [2, 'Benja', null],
      ],
      requireOrder: true,
    }
    const result = judge(actual, expected)
    expect(result.status).toBe('correct')
    expect(result.message).toContain('คำตอบถูกต้อง')
  })

  it('provides expected outputs for the 5 demo exercises', () => {
    expect(getExpectedForExercise('school-01', { mock: true })).toBeDefined()
    expect(getExpectedForExercise('school-01', { mock: true }).rows.length).toBe(2)

    expect(getExpectedForExercise('school-02', { mock: true })).toBeDefined()
    expect(getExpectedForExercise('school-02', { mock: true }).rows.length).toBe(2)

    expect(getExpectedForExercise('school-03', { mock: true })).toBeDefined()
    expect(getExpectedForExercise('school-03', { mock: true }).rows.length).toBe(2)

    expect(getExpectedForExercise('shop-01', { mock: true })).toBeDefined()
    expect(getExpectedForExercise('shop-01', { mock: true }).rows.length).toBe(2)

    expect(getExpectedForExercise('company-01', { mock: true })).toBeDefined()
    expect(getExpectedForExercise('company-01', { mock: true }).rows.length).toBe(3)

    expect(getExpectedForExercise('unknown-99')).toBeNull()
  })
  it('preserves text whitespace and rejects padded string values against expected', () => {
    const expected = getExpectedForExercise('school-01', { mock: true })
    const actual = {
      status: 'success',
      columns: ['id', 'name'],
      rows: [
        [1, ' Anan '],
        [2, 'Benja'],
      ],
    }
    const result = judge(actual, expected)
    expect(result.status).toBe('incorrect')
    expect(result.message).toContain('ข้อมูลแถวไม่ตรง')
    expect(result.details).toContain('แถวที่ 1')
  })
});