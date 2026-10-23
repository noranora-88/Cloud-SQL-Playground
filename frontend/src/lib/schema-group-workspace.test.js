import { describe, expect, it } from 'vitest'
import { getTableGroupKey, groupTables } from './schema-group.js'

// Since each user has its own database, /api/schema/metadata answers schema 'workspace' for every
// user, and the read-only samples are sample_* schemas copied into that database from the template.
const WORKSPACE = 'workspace'
const own = (name) => ({ name, table_name: name, schema: WORKSPACE, read_only: false })
const shared = (schema, table) => ({ name: `${schema}.${table}`, table_name: table, schema, read_only: true })

describe('schema-group with the workspace schema', () => {
  it('puts the user\'s own tables in the private group and the samples in their own groups', () => {
    expect(getTableGroupKey(own('students'), WORKSPACE)).toBe('user')
    expect(getTableGroupKey(shared('sample_school', 'students'), WORKSPACE)).toBe('sample_school')
    expect(getTableGroupKey(shared('sample_shop', 'orders'), WORKSPACE)).toBe('sample_shop')
    expect(getTableGroupKey(shared('sample_company', 'payroll'), WORKSPACE)).toBe('sample_company')
  })

  it('keeps a private table whose name looks like a sample in the private group', () => {
    // A user may create "sample_school.students" (a dotted name) in workspace.
    expect(getTableGroupKey(own('sample_school.students'), WORKSPACE)).toBe('user')
  })

  it('orders the private group first and labels it with the schema the user writes', () => {
    const groups = groupTables([
      shared('sample_company', 'payroll'), own('notes'), shared('sample_school', 'courses'),
      own('sample_school.students'), shared('sample_shop', 'orders'),
    ], WORKSPACE)
    expect(groups.map((g) => g.key)).toEqual(['user', 'sample_school', 'sample_shop', 'sample_company'])
    expect(groups[0].tables.map((t) => t.name)).toEqual(['notes', 'sample_school.students'])
    expect(groups[0].title).toContain(WORKSPACE)
    expect(groups.slice(1).every((g) => g.tables.every((t) => t.read_only))).toBe(true)
  })
})
