import { describe, it, expect } from 'vitest'
import { sampleSql } from './sample-sql.js'

describe('sample SQL', () => {
  it('qualifies read-only samples and preserves private quoted identifiers', () => {
    expect(sampleSql({ name: 'sample_school.students', schema: 'sample_school', table_name: 'students', read_only: true }))
      .toBe('SELECT * FROM "sample_school"."students" LIMIT 5;')
    expect(sampleSql({ name: 'odd"table' })).toBe('SELECT * FROM "odd""table" LIMIT 5;')
    expect(sampleSql({ name: 'my.table' })).toBe('SELECT * FROM "my.table" LIMIT 5;')
  })
})
