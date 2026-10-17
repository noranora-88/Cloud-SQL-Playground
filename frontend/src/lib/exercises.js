// Practice exercises that GET /datasets sends with each dataset (docs/api.md).
// An older API sends none; every function here then answers "no exercises" instead of failing.
const LEVELS = [[1, 'ระดับ 1 พื้นฐาน'], [2, 'ระดับ 2 ปานกลาง'], [3, 'ระดับ 3 ขั้นสูง']]
const DATASET_LEVELS = { easy: 'ง่าย', medium: 'ปานกลาง', hard: 'ยาก' }

export function exercisesOf(dataset) {
  const list = Array.isArray(dataset?.exercises) ? dataset.exercises : []
  const seen = new Set()
  return list
    .filter((item) => item && typeof item.id === 'string' && typeof item.solution === 'string' && item.solution.trim())
    .filter((item) => {
      if (seen.has(item.id)) return false
      seen.add(item.id)
      return true
    })
    .map((item) => ({
      id: item.id,
      level: [1, 2, 3].includes(item.level) ? item.level : 1,
      title: typeof item.title === 'string' && item.title.trim() ? item.title : item.id,
      prompt: String(item.prompt ?? ''),
      skills: Array.isArray(item.skills) ? item.skills.map(String) : [],
      hint: typeof item.hint === 'string' ? item.hint : '',
      solution: item.solution,
    }))
}

export function groupByLevel(exercises) {
  return LEVELS
    .map(([level, label]) => ({ level, label, items: exercises.filter((item) => item.level === level) }))
    .filter((group) => group.items.length)
}

// Name shown in the dataset selector. Any non-object, or a dataset without a usable name, still gets a label.
export function datasetName(dataset) {
  if (!dataset || typeof dataset !== 'object') return 'ชุดข้อมูล'
  return [dataset.name, dataset.dataset_id].find((text) => typeof text === 'string' && text.trim()) ?? 'ชุดข้อมูล'
}

// Small line under the selector: level, tables and exercises. The older API sends no level: nothing is shown.
export function datasetSummary(dataset) {
  if (!dataset || typeof dataset !== 'object') return ''
  const level = Object.hasOwn(DATASET_LEVELS, dataset.level) ? DATASET_LEVELS[dataset.level] : undefined
  if (!level) return ''
  const parts = [level]
  if (Array.isArray(dataset.tables)) parts.push(`${dataset.tables.length} ตาราง`)
  const count = exercisesOf(dataset).length
  if (count) parts.push(`${count} โจทย์`)
  return parts.join(' · ')
}

// True when every table of the dataset is in the user's schema (GET /api/schema/metadata).
export function isImported(dataset, metadata) {
  const wanted = Array.isArray(dataset?.tables) ? dataset.tables : []
  const tables = Array.isArray(metadata?.tables) ? metadata.tables : []
  const present = new Set(tables.filter((table) => table && typeof table === 'object').map((table) => table.name))
  return wanted.length > 0 && wanted.every((name) => present.has(name))
}

// Describe table presence, not import provenance or the contents of those tables.
export function personalDatasetNames(datasets, metadata) {
  const tables = (Array.isArray(metadata?.tables) ? metadata.tables : [])
    .filter((table) => table && !table.read_only)
  return (Array.isArray(datasets) ? datasets : [])
    .filter((dataset) => isImported(dataset, { tables }))
    .map(datasetName)
}

export const doneKey = (userId) => `sqlpg_done_${userId ?? 'unknown'}`

// Where the done marks are kept: localStorage, so they outlive the tab (the login itself lasts one tab).
// Null when the browser blocks storage; the marks then last until the page is reloaded.
export function markStorage(scope = globalThis) {
  try {
    return scope.localStorage ?? null
  } catch {
    return null
  }
}

// The exercises this account marked as done in this browser.
export function readDone(storage, userId) {
  try {
    const value = JSON.parse(storage.getItem(doneKey(userId)) || '[]')
    return new Set(Array.isArray(value) ? value.filter((id) => typeof id === 'string') : [])
  } catch {
    return new Set()
  }
}

// `shown` is the set of marks on screen. It decides the click, because storage can be unreadable or
// behind (a write that failed). The page follows other tabs through the `storage` event instead.
export function toggleDone(storage, userId, id, shown) {
  const done = new Set(shown ?? readDone(storage, userId))
  if (done.has(id)) done.delete(id)
  else done.add(id)
  try {
    storage.setItem(doneKey(userId), JSON.stringify([...done]))
  } catch {
    // Storage is missing, full or blocked: the marks then last until the page is reloaded.
  }
  return done
}

// Putting a solution into the editor replaces its text. Ask first when the user would lose SQL
// they typed and have not run with success (`lastRunSql` is the last statement that ran without an
// error). Nothing to lose: the untouched starting SQL, and the texts in `harmless`
// (one text or a list, e.g. the solution that was just inserted and not edited since).
export function needsConfirm(sql, lastRunSql, placeholder, harmless) {
  const current = (sql ?? '').trim()
  const safe = [lastRunSql, placeholder, ...(Array.isArray(harmless) ? harmless : [harmless])]
    .filter((text) => typeof text === 'string' && text.trim() !== '')
    .map((text) => text.trim())
  return current !== '' && !safe.includes(current)
}
