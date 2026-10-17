// Metadata uses qualified display names only for shared samples.
const quote = (name) => `"${String(name).replaceAll('"', '""')}"`
export function sampleSql(table) {
  const name = table.read_only && table.schema && table.table_name
    ? `${quote(table.schema)}.${quote(table.table_name)}` : quote(table.name)
  return `SELECT * FROM ${name} LIMIT 5;`
}
