import { expect, test } from 'vitest'
import { requiresSqlReview } from './sql-review.js'

test('plain read queries do not gain an extra confirmation', () => {
  for (const sql of ['SELECT 1;', 'SELECT * FROM students LIMIT 5;', 'SELECT s.name FROM students s JOIN enrollments e ON e.student_id = s.id;']) expect(requiresSqlReview(sql)).toBe(false)
})
test('writes, deletion and uncertain SQL require an explicit review', () => {
  for (const sql of ['DELETE FROM students;', 'DROP TABLE students;', 'TRUNCATE students;', 'UPDATE students SET name = 1;', 'SELECT * INTO new_table FROM students;', 'WITH x AS (DELETE FROM students RETURNING *) SELECT * FROM x;', 'SELECT side_effect();', 'SELECT 1; DELETE FROM students;', '-- note\nDELETE FROM students;', 'SELECT COUNT(*) FROM students;']) expect(requiresSqlReview(sql)).toBe(true)
})
test('server-forbidden commands remain server security errors', () => {
  for (const sql of ['DROP DATABASE demo;', 'ALTER USER student SET statement_timeout = 0;']) expect(requiresSqlReview(sql)).toBe(false)
})
