import { describe, expect, it } from 'vitest'
import { getTableGroupKey, groupTables } from './schema-group.js'

describe('schema-group', () => {
  it('correctly categorizes tables into their schema group', () => {
    expect(getTableGroupKey({ name: 'students', schema: 'user_123' })).toBe('user')
    expect(getTableGroupKey({ name: 'sample_school.courses', schema: 'sample_school' })).toBe('sample_school')
    expect(getTableGroupKey({ name: 'sample_shop.orders', schema: 'sample_shop' })).toBe('sample_shop')
    expect(getTableGroupKey({ name: 'sample_company.payroll', schema: 'sample_company' })).toBe('sample_company')
    expect(getTableGroupKey({ name: 'custom_shared', schema: 'shared_v1', read_only: true })).toBe('shared_v1')
    expect(getTableGroupKey({ name: 'sample_school.students', schema: 'user_demo', table_name: 'sample_school.students' }, 'user_demo')).toBe('user')
  })

  it('groups multiple tables and sorts user schema first', () => {
    const tables = [
      { name: 'sample_shop.orders', schema: 'sample_shop' },
      { name: 'students', schema: 'user_123' },
      { name: 'sample_school.courses', schema: 'sample_school' },
      { name: 'sample_company.payroll', schema: 'sample_company' },
      { name: 'enrollments', schema: 'user_123' },
    ]
    const groups = groupTables(tables, 'user_123')
    expect(groups.map((g) => g.key)).toEqual(['user', 'sample_school', 'sample_shop', 'sample_company'])
    expect(groups[0].tables).toHaveLength(2)
    expect(groups[0].isUser).toBe(true)
    expect(groups[1].tables).toHaveLength(1)
  })

  it('handles single group without error', () => {
    const tables = [{ name: 't1' }, { name: 't2' }]
    const groups = groupTables(tables, 'user_demo')
    expect(groups).toHaveLength(1)
    expect(groups[0].key).toBe('user')
    expect(groups[0].tables).toHaveLength(2)
  })
})
