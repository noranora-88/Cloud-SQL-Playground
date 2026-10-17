import { describe, expect, it } from 'vitest'
import { toCsv } from './csv.js'

describe('toCsv', () => {
  it('preserves Thai text and escapes quoted Thai cells', () => {
    expect(toCsv(['ชื่อ'], [['ชัย นักเรียน'], ['ชื่อ, "ทดสอบ"']])).toBe('ชื่อ\r\nชัย นักเรียน\r\n"ชื่อ, ""ทดสอบ"""')
  })
  it('escapes commas, quotes and newlines and blanks nulls', () => {
    expect(toCsv(['a', 'b'], [[1, null], ['x,y', 'say "hi"'], ['l1\nl2', 0]])).toBe(
      'a,b\r\n1,\r\n"x,y","say ""hi"""\r\n"l1\nl2",0',
    )
  })
  it('stops a spreadsheet from running text cells and headers as formulas', () => {
    const rows = [['=HYPERLINK("http://x","y")'], ['+1+1'], ['-2+3'], ['@SUM(A1)'], ['\t=1'], ['\r=1']]
    expect(toCsv(['=cmd'], rows)).toBe(
      [`'=cmd`, `"'=HYPERLINK(""http://x"",""y"")"`, `'+1+1`, `'-2+3`, `'@SUM(A1)`, `'\t=1`, `"'\r=1"`].join('\r\n'),
    )
  })
  it('leaves numbers and ordinary text alone', () => {
    expect(toCsv(['n', 't'], [[-5, 'a=b'], [-0.25, 'x-y'], [3, '1+1']])).toBe('n,t\r\n-5,a=b\r\n-0.25,x-y\r\n3,1+1')
  })
})
