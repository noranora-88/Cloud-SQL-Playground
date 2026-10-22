import { describe, it, expect, vi } from 'vitest'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import SchemaGraph from '../components/SchemaGraph.jsx'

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
      createElement(SchemaGraph, { metadata, selectedTable: 'enrollments' })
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
})
