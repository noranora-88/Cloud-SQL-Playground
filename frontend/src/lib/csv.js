// Export CSV in the browser with RFC 4180 escaping.
// A spreadsheet runs a cell that starts with = + - @ (or a tab or carriage return) as a formula.
// Text that starts that way gets a leading apostrophe, which makes the spreadsheet show it as text.
// Numbers are left as they are, so -5 from a numeric column stays a number.
const FORMULA_START = /^[=+\-@\t\r]/

export function toCsv(columns, rows) {
  const cell = (v) => {
    if (v === null || v === undefined) return ''
    let s = typeof v === 'object' ? JSON.stringify(v) : String(v)
    if (typeof v === 'string' && FORMULA_START.test(s)) s = `'${s}`
    return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
  }
  return [columns, ...rows].map((r) => r.map(cell).join(',')).join('\r\n')
}

export function downloadCsv(columns, rows, filename = 'result.csv') {
  const blob = new Blob(['﻿' + toCsv(columns, rows)], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  // Give the browser time to start consuming the Blob before releasing it.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
