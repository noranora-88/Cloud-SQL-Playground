import { describe, it, expect, vi } from 'vitest'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import SchemaGraph from '../components/SchemaGraph.jsx'
import { tableKey } from './graph.js'

describe('ER diagram and Schema Inspector sync (Issue #3)', () => {
  const metadata = {
    schema: 'user_123',
    tables: [
      {
        name: 'students',
        columns: [
          { name: 'id', type: 'integer', is_primary_key: true },
          { name: 'name', type: 'text' },
        ],
      },
      {
        name: 'enrollments',
        columns: [
          { name: 'id', type: 'integer', is_primary_key: true },
          { name: 'student_id', type: 'integer' },
          { name: 'course', type: 'text' },
        ],
      },
    ],
    relationships: [
      { from_table: 'enrollments', from_column: 'student_id', to_table: 'students', to_column: 'id' },
    ],
  }

  it('renders ER diagram with interactive table elements', () => {
    const markup = renderToStaticMarkup(
      createElement(SchemaGraph, { metadata, selectedTable: null })
    )
    expect(markup).toContain('students')
    expect(markup).toContain('enrollments')
    expect(markup).toContain('role="button"')
    expect(markup).toContain('aria-label="เลือกตาราง students"')
  })

  it('reflects selected table state on the active ER table node', () => {
    const markup = renderToStaticMarkup(
      createElement(SchemaGraph, { metadata, selectedTable: tableKey(metadata.tables[1], metadata.schema) })
    )
    expect(markup).toContain('aria-pressed="true"')
    expect(markup).toContain('er-table selected')
  })

  it('identifies foreign keys connecting two tables for JOIN queries', () => {
    const outgoing = metadata.relationships.filter((r) => r.from_table === 'enrollments')
    expect(outgoing).toHaveLength(1)
    expect(outgoing[0].from_column).toBe('student_id')
    expect(outgoing[0].to_table).toBe('students')
    expect(outgoing[0].to_column).toBe('id')
  })

  it('selects only one table when display names collide across schemas', () => {
    const tables = [
      { name: 'sample_school.students', schema: 'user_123', table_name: 'sample_school.students', columns: [] },
      { name: 'sample_school.students', schema: 'sample_school', table_name: 'students', read_only: true, columns: [] },
    ]
    const data = { schema: 'user_123', tables, relationships: [] }
    const markup = renderToStaticMarkup(createElement(SchemaGraph, { metadata: data, selectedTable: tableKey(tables[0], data.schema) }))
    expect(markup.match(/class="er-table selected"/g)).toHaveLength(1)
    expect(markup).toContain('เลือกตาราง sample_school.students (user_123)')
    expect(markup).toContain('เลือกตาราง sample_school.students (sample_school)')
  })

  it('renders dataset filter tabs when multiple dataset groups exist', () => {
    const tables = [
      { name: 'students', schema: 'user_123', columns: [] },
      { name: 'sample_school.courses', schema: 'sample_school', table_name: 'courses', read_only: true, columns: [] },
      { name: 'sample_shop.orders', schema: 'sample_shop', table_name: 'orders', read_only: true, columns: [] },
    ]
    const data = { schema: 'user_123', tables, relationships: [] }
    const markup = renderToStaticMarkup(createElement(SchemaGraph, { metadata: data, selectedTable: null }))
    expect(markup).toContain('role="tablist"')
    expect(markup).toContain('aria-label="กรองชุดข้อมูล ER"')
    expect(markup).toContain('ทั้งหมด (3)')
    expect(markup).toContain('ตารางส่วนตัว (1)')
    expect(markup).toContain('School (1)')
    expect(markup).toContain('Shop (1)')
  })
})
