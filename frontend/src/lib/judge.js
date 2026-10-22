// Automated verification / judge for practice exercises (Issue #5).
// Compares query result sets (columns & rows) without fixing SQL text format.

export function normalizeValue(val) {
  if (val === null || val === undefined) return null
  if (typeof val === 'number') return val
  if (typeof val === 'string') {
    // Only normalize numeric representations without altering general text whitespace
    if (/^-?\d+(\.\d+)?$/.test(val)) {
      const num = Number(val)
      if (!Number.isNaN(num)) return num
    }
    return val
  }
  return val
}

export function valuesMatch(a, b) {
  const normA = normalizeValue(a)
  const normB = normalizeValue(b)
  if (normA === null && normB === null) return true
  if (normA === null || normB === null) return false
  if (typeof normA === 'number' && typeof normB === 'number') {
    return Math.abs(normA - normB) < 1e-6
  }
  return normA === normB
}

export function rowsMatch(rowA, rowB) {
  if (!Array.isArray(rowA) || !Array.isArray(rowB)) return false
  if (rowA.length !== rowB.length) return false
  return rowA.every((val, idx) => valuesMatch(val, rowB[idx]))
}

export function judge(actual, expected) {
  if (!actual) return { status: 'idle', message: '' }
  if (actual.status === 'idle') return { status: 'idle', message: '' }

  if (actual.status === 'error' || actual.error) {
    return {
      status: 'error',
      message: 'คำสั่งมีข้อผิดพลาด (Runtime Error)',
      details: String(actual.error || 'Syntax or Execution Error'),
    }
  }

  if (!expected) return { status: 'idle', message: '' }
  if (actual.truncated) return { status: 'incorrect', message: 'ผลลัพธ์ถูกตัด จึงยังตรวจคำตอบครบไม่ได้' }

  // 1. Column matching (case-insensitive)
  const actualCols = (actual.columns || []).map((c) => String(c).toLowerCase().trim())
  const expectedCols = (expected.columns || []).map((c) => String(c).toLowerCase().trim())
  if (new Set(actualCols).size !== actualCols.length || new Set(expectedCols).size !== expectedCols.length) {
    return { status: 'incorrect', message: 'ชื่อคอลัมน์ซ้ำ กรุณาตั้งชื่อคอลัมน์ให้แยกกัน' }
  }

  const missing = expectedCols.filter((ec) => !actualCols.includes(ec))
  if (missing.length > 0) {
    return {
      status: 'incorrect',
      message: 'คอลัมน์ไม่ครบตามที่โจทย์ต้องการ',
      details: `ขาดคอลัมน์: ${missing.join(', ')}`,
    }
  }

  const extra = actualCols.filter((ac) => !expectedCols.includes(ac))
  if (extra.length > 0) {
    return {
      status: 'incorrect',
      message: 'มีคอลัมน์เกินกว่าที่โจทย์ต้องการ',
      details: `คอลัมน์ที่ไม่จำเป็น: ${extra.join(', ')}`,
    }
  }

  // 2. Row count matching
  const actualRows = actual.rows || []
  const expectedRows = expected.rows || []

  if (actualRows.length !== expectedRows.length) {
    return {
      status: 'incorrect',
      message: 'จำนวนแถวไม่ตรงกับที่โจทย์ต้องการ',
      details: `คาดหวัง ${expectedRows.length} แถว แต่ได้รับ ${actualRows.length} แถว`,
    }
  }

  // Map actual row values to match expected column order if columns are reordered
  const colIndices = expectedCols.map((ec) => actualCols.indexOf(ec))
  const reorderedActualRows = actualRows.map((row) => colIndices.map((idx) => row[idx]))

  // 3. Row contents matching
  if (expected.requireOrder !== false) {
    for (let i = 0; i < expectedRows.length; i++) {
      if (!rowsMatch(reorderedActualRows[i], expectedRows[i])) {
        return {
          status: 'incorrect',
          message: 'ข้อมูลแถวไม่ตรงกับที่โจทย์ต้องการ',
          details: `แถวที่ ${i + 1} ไม่ตรงกับเฉลย`,
        }
      }
    }
  } else {
    // Multiset matching for unordered comparison
    const remainingExpected = [...expectedRows]
    for (const actualRow of reorderedActualRows) {
      const matchIdx = remainingExpected.findIndex((expRow) => rowsMatch(actualRow, expRow))
      if (matchIdx === -1) {
        return {
          status: 'incorrect',
          message: 'ข้อมูลแถวไม่ตรงกับที่โจทย์ต้องการ',
          details: 'มีข้อมูลแถวที่ไม่ตรงกับเฉลย',
        }
      }
      remainingExpected.splice(matchIdx, 1)
    }
  }

  return {
    status: 'correct',
    message: 'คำตอบถูกต้อง! ผลลัพธ์ตรงกับที่โจทย์ต้องการ',
  }
}

// Expected result-sets for the initial 5 practice exercises
const DEMO_EXPECTED = {
  'school-01': {
    columns: ['id', 'name'],
    rows: [
      [1, 'Anan'],
      [2, 'Benja'],
    ],
    requireOrder: true,
  },
  'school-02': {
    columns: ['id', 'student_id', 'course'],
    rows: [
      [1, 1, 'SQL Basics'],
      [2, 2, 'Database Design'],
    ],
    requireOrder: true,
  },
  'school-03': {
    columns: ['name', 'course'],
    rows: [
      ['Anan', 'SQL Basics'],
      ['Benja', 'Database Design'],
    ],
    requireOrder: false,
  },
  'shop-01': {
    columns: ['id', 'title'],
    rows: [
      [1, 'Notebook'],
      [2, 'Pen'],
    ],
    requireOrder: true,
  },
  'company-01': {
    columns: ['id', 'name', 'department_id', 'manager_id', 'job_title', 'hire_date', 'resigned_date', 'base_salary'],
    rows: [
      [1, 'Anan', 1, null, 'Engineering Manager', '2019-03-01', null, 85000],
      [2, 'Benja', 1, 1, 'Software Engineer', '2021-06-15', null, 52000],
      [3, 'Chai', 2, 1, 'Sales Executive', '2022-01-10', null, 38000],
    ],
    requireOrder: true,
  },
}

export function getExpectedForExercise(exerciseId, { mock = false } = {}) {
  return mock ? DEMO_EXPECTED[exerciseId] ?? null : null
}
