import { createElement } from 'react'
import { expect, test } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import ExerciseVerdict from '../components/ExerciseVerdict.jsx'

test('only shows a verdict for the exact exercise, dataset and SQL that ran', () => {
  const props = { exerciseId: 'school-01', datasetId: 'school', sql: 'SELECT 1;', mock: true,
    assessment: { exerciseId: 'school-01', datasetId: 'school', sql: 'SELECT 1;', verdict: { status: 'correct', message: 'คำตอบถูกต้อง' } } }
  expect(renderToStaticMarkup(createElement(ExerciseVerdict, props))).toContain('คำตอบถูกต้อง')
  for (const change of [{ sql: 'SELECT 2;' }, { exerciseId: 'school-02' }, { datasetId: 'company' }]) {
    expect(renderToStaticMarkup(createElement(ExerciseVerdict, { ...props, ...change }))).not.toContain('คำตอบถูกต้อง')
  }
})

test('real datasets never display mock grading', () => {
  expect(renderToStaticMarkup(createElement(ExerciseVerdict, { exerciseId: 'school-01', mock: false }))).toContain('ยังไม่รองรับการตรวจคำตอบอัตโนมัติ')
})

