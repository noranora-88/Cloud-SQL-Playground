// Helper to group tables by schema / dataset for inspector and ER diagram filtering.

export function getTableGroupKey(table, defaultSchema = '') {
  const schema = String(table?.schema ?? defaultSchema ?? '').toLowerCase()
  const def = String(defaultSchema ?? '').toLowerCase()
  if (!table?.read_only && (schema === def || schema.startsWith('user_') || (!table?.schema && !table?.table_name))) {
    return 'user'
  }
  if (schema.startsWith('sample_school') || String(table?.name ?? '').toLowerCase().startsWith('sample_school.')) return 'sample_school'
  if (schema.startsWith('sample_shop') || String(table?.name ?? '').toLowerCase().startsWith('sample_shop.')) return 'sample_shop'
  if (schema.startsWith('sample_company') || String(table?.name ?? '').toLowerCase().startsWith('sample_company.')) return 'sample_company'
  if (table?.read_only) return schema || 'shared'
  return 'user'
}

export function groupTables(tables = [], defaultSchema = '') {
  const map = new Map()
  const meta = {
    user: { title: `พื้นที่ส่วนตัว (${defaultSchema || 'คุณ'})`, shortLabel: 'ตารางส่วนตัว' },
    sample_school: { title: 'ตัวอย่างกลาง: School (โรงเรียน)', shortLabel: 'School' },
    sample_shop: { title: 'ตัวอย่างกลาง: Shop (ร้านค้า)', shortLabel: 'Shop' },
    sample_company: { title: 'ตัวอย่างกลาง: Company (บริษัท)', shortLabel: 'Company' },
  }
  const order = ['user', 'sample_school', 'sample_shop', 'sample_company']

  for (const t of tables) {
    const key = getTableGroupKey(t, defaultSchema)
    if (!map.has(key)) {
      const info = meta[key] || { title: `ชุดข้อมูล ${key}`, shortLabel: key }
      map.set(key, {
        key,
        title: info.title,
        shortLabel: info.shortLabel,
        isUser: key === 'user',
        tables: [],
      })
    }
    map.get(key).tables.push(t)
  }

  return Array.from(map.values()).sort((a, b) => {
    const ia = order.indexOf(a.key)
    const ib = order.indexOf(b.key)
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib)
  })
}
