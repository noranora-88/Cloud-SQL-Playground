import { readdirSync, readFileSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { gzipSync } from 'node:zlib'

const dist = resolve(process.argv[2] || 'dist')
const assets = readdirSync(join(dist, 'assets')).filter(name => /\.(js|css)$/.test(name)).map(name => {
  const data = readFileSync(join(dist, 'assets', name))
  return { name, bytes: data.length, gzipBytes: gzipSync(data).length }
})
const sum = (pattern, field) => assets.filter(a => pattern.test(a.name)).reduce((n, a) => n + a[field], 0)
const checks = [
  { name: 'editor JS gzip bytes', actual: sum(/^Editor-.*\.js$/, 'gzipBytes'), limit: 720000 },
  { name: 'all JS bytes including worker', actual: sum(/\.js$/, 'bytes'), limit: 3400000 },
  { name: 'all JS gzip bytes including worker', actual: sum(/\.js$/, 'gzipBytes'), limit: 910000 },
  { name: 'all CSS gzip bytes', actual: sum(/\.css$/, 'gzipBytes'), limit: 21000 },
].map(c => ({ ...c, passed: c.actual > 0 && c.actual <= c.limit }))
const passed = checks.every(c => c.passed)
console.log(JSON.stringify({ status: passed ? 'PASS' : 'FAIL', scope: 'Build payload budgets; not field Web Vitals', checks, assets }, null, 2))
process.exitCode = passed ? 0 : 1
