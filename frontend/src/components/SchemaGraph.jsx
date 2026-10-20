import { GAP, WIDTH, edgePath, tableKey, relationshipKey } from '../lib/graph.js'
const ROW = 26
const columnsPerRow = 2

export default function SchemaGraph({ metadata }) {
  const tables = metadata?.tables ?? []
  if (!tables.length) return <p className="muted">นำเข้าชุดข้อมูลเพื่อดูแผนภาพความสัมพันธ์</p>
  const maxColumns = Math.max(...tables.map((t) => t.columns.length))
  const height = 50 + maxColumns * ROW
  const diagramWidth = Math.min(tables.length, columnsPerRow) * (WIDTH + GAP) + 48
  const positions = new Map(tables.map((table, index) => [tableKey(table, metadata.schema), {
    x: 24 + (index % columnsPerRow) * (WIDTH + GAP),
    y: 24 + Math.floor(index / columnsPerRow) * (height + GAP),
    table,
  }]))
  const relationships = metadata.relationships ?? []
  return (
    <div className="schema-graph" role="region" aria-label="เลื่อนแผนภาพ ER" tabIndex={0}>
      <p className="muted small">เลื่อนซ้าย–ขวาเพื่อดูแผนภาพทั้งหมด ใช้ปุ่มลูกศรเมื่อโฟกัสอยู่ในแผนภาพ</p>
      <p id="er-text-alternative" className="sr-only">โครงสร้างแบบข้อความ: อ่านชื่อ คอลัมน์ ชนิดข้อมูล และ Primary key ใน “ตารางที่ใช้งานได้” ความสัมพันธ์ของ Foreign key อยู่ในรายการใต้แผนภาพ</p>
      <svg style={{ minWidth: diagramWidth }} role="img" aria-label="ER diagram แสดงตาราง คอลัมน์ และความสัมพันธ์" aria-describedby="er-text-alternative"
        viewBox={`0 0 ${diagramWidth} ${Math.ceil(tables.length / columnsPerRow) * (height + GAP) + 48}`}>
        <defs>
          <marker id="fk-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="currentColor" />
          </marker>
        </defs>
        {relationships.map((relation, index) => {
          const fromKey = relationshipKey(relation, 'from', metadata)
          const toKey = relationshipKey(relation, 'to', metadata)
          const from = positions.get(fromKey)
          const to = positions.get(toKey)
          if (!from || !to) return null
          const fromIndex = from.table.columns.findIndex((c) => c.name === relation.from_column)
          const toIndex = to.table.columns.findIndex((c) => c.name === relation.to_column)
          const y1 = from.y + 55 + Math.max(0, fromIndex) * ROW
          const y2 = to.y + 55 + Math.max(0, toIndex) * ROW
          const self = fromKey === toKey
          return <path key={index} className={self ? 'fk-edge fk-self' : 'fk-edge'} markerEnd="url(#fk-arrow)"
            d={edgePath(from, to, y1, y2)}>
            <title>{relation.from_table}.{relation.from_column} → {relation.to_table}.{relation.to_column}</title>
          </path>
        })}
        {tables.map((table) => {
          const key = tableKey(table, metadata.schema)
          const { x, y } = positions.get(key)
          return <g key={key} transform={`translate(${x}, ${y})`} className="er-table">
            <rect width={WIDTH} height={height} rx="10" />
            <text x="14" y="28" className="er-title">{table.name}</text>
            <line x1="0" x2={WIDTH} y1="40" y2="40" />
            {table.columns.map((column, index) => <text key={column.name} x="14" y={59 + index * ROW}>
              {column.is_primary_key ? 'PK · ' : ''}{column.name} · {column.type}
            </text>)}
          </g>
        })}
      </svg>
      <p className="muted small">PK = Primary key · ลูกศรจาก Foreign key ไปยังตารางที่อ้างอิง</p>
      {relationships.length > 0 && <ul className="relationship-list">
        {relationships.map((r, index) => <li key={index}>{r.from_table}.{r.from_column} → {r.to_table}.{r.to_column}</li>)}
      </ul>}
    </div>
  )
}
