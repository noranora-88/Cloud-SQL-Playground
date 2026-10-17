import { expect, test } from 'vitest'
import { edgePath, tableKey, relationshipKey } from './graph.js'

test('private literal dotted names and shared qualified names have distinct identities', () => {
  const own = { name: 'sample_school.students' }
  const shared = { name: 'sample_school.students', schema: 'sample_school', table_name: 'students' }
  expect(tableKey(own, 'user_abc')).not.toBe(tableKey(shared, 'user_abc'))
  expect(tableKey({ name: 'b.c' }, 'a')).not.toBe(tableKey({ name: 'c' }, 'a.b'))
})

test('relationship endpoints use actual schemas when display names collide', () => {
  const meta = { schema: 'user_abc', tables: [{ name: 'sample_school.students' },
    { name: 'sample_school.students', schema: 'sample_school', table_name: 'students' }] }
  const own = { to_schema: 'user_abc', to_table_name: 'sample_school.students' }
  const shared = { to_schema: 'sample_school', to_table_name: 'students' }
  expect(relationshipKey(own, 'to', meta)).toBe(tableKey(meta.tables[0], meta.schema))
  expect(relationshipKey(shared, 'to', meta)).toBe(tableKey(meta.tables[1], meta.schema))
  expect(relationshipKey({ to_table: 'sample_school.students' }, 'to', meta)).toBeNull()
})

test('legacy metadata still resolves unambiguous private and shared endpoints', () => {
  const meta = { schema: 'user_abc', tables: [{ name: 'students' },
    { name: 'sample_school.students', schema: 'sample_school', table_name: 'students' }] }
  expect(relationshipKey({ from_table: 'students' }, 'from', meta)).toBe(tableKey(meta.tables[0], meta.schema))
  expect(relationshipKey({ to_table: 'sample_school.students' }, 'to', meta)).toBe(tableKey(meta.tables[1], meta.schema))
})

test('an edge between the two columns of the grid is drawn as before', () => {
  expect(edgePath({ x: 24, y: 24 }, { x: 404, y: 24 }, 79, 105)).toBe('M304,79 C354,79 354,105 404,105')
  expect(edgePath({ x: 404, y: 24 }, { x: 24, y: 24 }, 79, 105)).toBe('M404,79 C354,79 354,105 304,105')
})

test('a self reference loops out of the right side and comes back at another row', () => {
  expect(edgePath({ x: 24, y: 24 }, { x: 24, y: 24 }, 157, 79)).toBe('M304,157 C350,157 350,79 304,79')
})

test('a self reference on one row still has a visible loop', () => {
  expect(edgePath({ x: 24, y: 24 }, { x: 24, y: 24 }, 79, 79)).toBe('M304,79 C350,79 350,93 304,93')
})

test('tables stacked in one grid column are joined through the gap, not across a box', () => {
  expect(edgePath({ x: 24, y: 300 }, { x: 24, y: 24 }, 355, 79)).toBe('M304,355 C340,355 340,79 304,79')
})
