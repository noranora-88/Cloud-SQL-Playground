import { expect, test } from 'vitest'
import { datasetName, datasetSummary, doneKey, exercisesOf, groupByLevel, isImported, markStorage, needsConfirm, personalDatasetNames, readDone, toggleDone } from './exercises.js'

const exercise = (id, level, extra = {}) => ({
  id, level, title: `โจทย์ ${id}`, prompt: 'ทำตามนี้', skills: ['WHERE'], hint: 'คำใบ้', solution: 'SELECT 1;', ...extra,
})
const memory = () => {
  const data = new Map()
  return { getItem: (key) => data.get(key) ?? null, setItem: (key, value) => data.set(key, String(value)), data }
}

test('personal context excludes shared samples and requires all tables of each named dataset', () => {
  const catalog = [{ name: 'School', tables: ['students', 'enrollments'] }, { name: 'Shop', tables: ['orders'] }]
  expect(personalDatasetNames(catalog, { tables: [{ name: 'students' }, { name: 'enrollments', read_only: true }, { name: 'orders', read_only: true }] })).toEqual([])
  expect(personalDatasetNames(catalog, { tables: [{ name: 'students' }, { name: 'enrollments' }, { name: 'custom_table' }] })).toEqual(['School'])
  expect(personalDatasetNames(catalog, { tables: [{ name: 'students' }, { name: 'enrollments' }, { name: 'orders' }] })).toEqual(['School', 'Shop'])
  expect(personalDatasetNames(catalog, null)).toEqual([])
})

test('groups exercises by level, keeps their order and leaves out an empty level', () => {
  const groups = groupByLevel(exercisesOf({ exercises: [exercise('a-01', 1), exercise('a-02', 3), exercise('a-03', 1)] }))
  expect(groups.map((group) => [group.level, group.items.map((item) => item.id)])).toEqual([[1, ['a-01', 'a-03']], [3, ['a-02']]])
  expect(groups[0].label).toBe('ระดับ 1 พื้นฐาน')
})

test('an older API without exercises gives an empty list, not an error', () => {
  for (const dataset of [undefined, null, {}, { exercises: null }, { exercises: 'x' }, { exercises: [] }]) {
    expect(exercisesOf(dataset)).toEqual([])
    expect(groupByLevel(exercisesOf(dataset))).toEqual([])
  }
})

test('an exercise with missing fields gets safe defaults; one without an id or a solution is dropped', () => {
  const list = exercisesOf({ exercises: [
    { id: 'a-01', solution: 'SELECT 1;' },
    { id: 'a-02', level: 9, title: 5, skills: 'JOIN', hint: null, solution: 'SELECT 2;' },
    { id: 'a-03', solution: '   ' }, { solution: 'SELECT 3;' }, null, 'text',
  ] })
  expect(list).toEqual([
    { id: 'a-01', level: 1, title: 'a-01', prompt: '', skills: [], hint: '', solution: 'SELECT 1;' },
    { id: 'a-02', level: 1, title: 'a-02', prompt: '', skills: [], hint: '', solution: 'SELECT 2;' },
  ])
})

test('an exercise id seen earlier is dropped, and a title that is not a non-empty string falls back to the id', () => {
  const list = exercisesOf({ exercises: [
    { id: 'a-01', title: 'ก', solution: 'SELECT 1;' }, { id: 'a-01', title: 'ข', solution: 'SELECT 2;' },
    { id: 'a-02', title: '', solution: 'SELECT 3;' }, { id: 'a-03', title: {}, solution: 'SELECT 4;' },
  ] })
  expect(list.map((item) => [item.id, item.title, item.solution])).toEqual([
    ['a-01', 'ก', 'SELECT 1;'], ['a-02', 'a-02', 'SELECT 3;'], ['a-03', 'a-03', 'SELECT 4;'],
  ])
})

test('the dataset name never throws or shows inherited text, whatever the API sends', () => {
  expect(datasetName(null)).toBe('ชุดข้อมูล')
  expect(datasetName(undefined)).toBe('ชุดข้อมูล')
  expect(datasetName('x')).toBe('ชุดข้อมูล')
  expect(datasetName({})).toBe('ชุดข้อมูล')
  expect(datasetName({ dataset_id: 'shop' })).toBe('shop')
  expect(datasetName({ name: '', dataset_id: 'shop', level: 'easy', tables: ['a'] })).toBe('shop')
  expect(datasetName({ name: 'A', level: 'constructor', tables: ['a'] })).toBe('A')
})

test('the dataset summary is empty for anything that is not a dataset with a known level', () => {
  for (const dataset of [null, undefined, 'x', {}, { name: 'A', tables: ['a'] }]) expect(datasetSummary(dataset)).toBe('')
  expect(datasetSummary({ name: 'A', level: 'constructor', tables: ['a'] })).toBe('')
  expect(datasetSummary({ name: 'A', level: 'toString', tables: ['a'] })).toBe('')
})

test('a malformed schema metadata counts as nothing imported instead of throwing', () => {
  const dataset = { tables: ['students', 'enrollments'] }
  expect(isImported(dataset, { tables: 'x' })).toBe(false)
  expect(isImported(dataset, { tables: [null, 5, { name: 'students' }] })).toBe(false)
})

test('the dataset summary adds level, tables and exercises only when the API sends a level', () => {
  expect(datasetSummary({ name: 'บริษัท', level: 'hard', tables: ['a', 'b', 'c'], exercises: [exercise('c-01', 1)] }))
    .toBe('ยาก · 3 ตาราง · 1 โจทย์')
  expect(datasetSummary({ name: 'ร้าน', level: 'medium', tables: ['a'] })).toBe('ปานกลาง · 1 ตาราง')
  expect(datasetSummary({ level: 'easy' })).toBe('ง่าย')
})

test('done marks are kept per account and survive corrupted storage', () => {
  const storage = memory()
  expect([...toggleDone(storage, 'aaa', 'school-01')]).toEqual(['school-01'])
  expect([...toggleDone(storage, 'aaa', 'school-02')]).toEqual(['school-01', 'school-02'])
  expect([...toggleDone(storage, 'aaa', 'school-01')]).toEqual(['school-02'])
  expect([...readDone(storage, 'bbb')]).toEqual([])
  expect(storage.data.get('sqlpg_done_aaa')).toBe('["school-02"]')
  storage.setItem('sqlpg_done_aaa', '{not json')
  expect([...readDone(storage, 'aaa')]).toEqual([])
  storage.setItem('sqlpg_done_aaa', '{"school-01":true}')
  expect([...readDone(storage, 'aaa')]).toEqual([])
  const full = { getItem: () => null, setItem: () => { throw new Error('quota') } }
  expect([...toggleDone(full, 'aaa', 'school-01')]).toEqual(['school-01'])
})

test('asks before replacing SQL that was typed and not run', () => {
  const placeholder = 'SELECT * FROM students LIMIT 5;'
  expect(needsConfirm('', '', placeholder)).toBe(false)
  expect(needsConfirm('   ', 'SELECT 1', placeholder)).toBe(false)
  expect(needsConfirm(placeholder, '', placeholder)).toBe(false)
  expect(needsConfirm('SELECT 2', 'SELECT 2 ', placeholder)).toBe(false)
  expect(needsConfirm('SELECT 3', 'SELECT 2', placeholder)).toBe(true)
  expect(needsConfirm('SELECT 3', undefined, placeholder)).toBe(true)
})

test('the solution that was just inserted is nothing to lose until the user edits it', () => {
  const placeholder = 'SELECT * FROM students LIMIT 5;'
  expect(needsConfirm('SELECT 4', '', placeholder, 'SELECT 4')).toBe(false)
  expect(needsConfirm('SELECT 4 ', '', placeholder, 'SELECT 4')).toBe(false)
  expect(needsConfirm('SELECT 4, 5', '', placeholder, 'SELECT 4')).toBe(true)
  expect(needsConfirm('SELECT 4', '', placeholder, ['SELECT 1', 'SELECT 4'])).toBe(false)
  expect(needsConfirm('SELECT 4', '', placeholder, undefined)).toBe(true)
  expect(needsConfirm('SELECT 4', '', placeholder, null)).toBe(true)
  expect(needsConfirm('SELECT 4', '', placeholder, '')).toBe(true)
})

test('a dataset counts as imported only when all of its tables are in the schema', () => {
  const dataset = { tables: ['students', 'enrollments'] }
  const schema = (...names) => ({ tables: names.map((name) => ({ name })) })
  expect(isImported(dataset, schema('students', 'enrollments', 'notes'))).toBe(true)
  expect(isImported(dataset, schema('students'))).toBe(false)
  expect(isImported(dataset, null)).toBe(false)
  expect(isImported({}, schema('students'))).toBe(false)
  expect(isImported(undefined, schema('students'))).toBe(false)
})
test('done marks are kept in localStorage, or nowhere when the browser blocks it', () => {
  const storage = memory()
  expect(markStorage({ localStorage: storage })).toBe(storage)
  expect(markStorage({})).toBe(null)
  const blocked = Object.defineProperty({}, 'localStorage', { get() { throw new Error('SecurityError') } })
  expect(markStorage(blocked)).toBe(null)
  expect([...readDone(null, 'aaa')]).toEqual([])
})

test('a toggle starts from the marks on screen, so marks survive storage that cannot be read or written', () => {
  const shown = new Set(['school-01'])
  expect([...toggleDone(null, 'aaa', 'school-02', shown)]).toEqual(['school-01', 'school-02'])
  expect([...toggleDone(null, 'aaa', 'school-01', shown)]).toEqual([])
  const full = { getItem: () => null, setItem: () => { throw new Error('quota') } }
  expect([...toggleDone(full, 'aaa', 'school-02', shown)]).toEqual(['school-01', 'school-02'])
  expect([...shown]).toEqual(['school-01'])
})

test('a toggle writes the marks on screen; a mark removed on screen does not come back from storage', () => {
  const storage = memory()
  storage.setItem(doneKey('aaa'), '["shop-01"]')
  expect(doneKey('aaa')).toBe('sqlpg_done_aaa')
  expect([...toggleDone(storage, 'aaa', 'school-01')]).toEqual(['shop-01', 'school-01'])
  expect([...toggleDone(storage, 'aaa', 'school-02', new Set())]).toEqual(['school-02'])
  expect(storage.data.get('sqlpg_done_aaa')).toBe('["school-02"]')
})
