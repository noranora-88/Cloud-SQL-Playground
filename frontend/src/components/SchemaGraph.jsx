import { useState } from 'react'
import { GAP, WIDTH, edgePath, tableKey, relationshipKey } from '../lib/graph.js'

const ROW = 24
const columnsPerRow = 2
const V_GAP = 32

export default function SchemaGraph({ metadata }) {
  const [zoom, setZoom] = useState(1)
  const tables = metadata?.tables ?? []
  if (!tables.length) return <p className="muted">นำเข้าชุดข้อมูลเพื่อดูแผนภาพความสัมพันธ์</p>

  const tableHeight = (t) => 46 + (t?.columns?.length ?? 0) * ROW
  const numRows = Math.ceil(tables.length / columnsPerRow)
  const rowYs = []
  let curY = 24
  for (let r = 0; r < numRows; r++) {
    rowYs[r] = curY
    const t0 = tables[r * columnsPerRow]
    const t1 = tables[r * columnsPerRow + 1]
    const rh = Math.max(tableHeight(t0), t1 ? tableHeight(t1) : 0)
    curY += rh + V_GAP
  }
  const diagramHeight = curY + 12
  const diagramWidth = Math.min(tables.length, columnsPerRow) * (WIDTH + GAP) + 48

  const positions = new Map(tables.map((table, index) => {
    const r = Math.floor(index / columnsPerRow)
    const col = index % columnsPerRow
    return [tableKey(table, metadata.schema), {
      x: 24 + col * (WIDTH + GAP),
      y: rowYs[r],
      table,
    }]
  }))

  const relationships = metadata.relationships ?? []

  return (
    <div className="schema-graph" role="region" aria-label="เลื่อนแผนภาพ ER" tabIndex={0}>
      <div className="schema-graph-header">
        <p className="muted small">ตารางทั้งหมด ({tables.length}) · ใช้ปุ่มย่อ/ขยายเพื่อดูภาพรวมหรืออ่านรายละเอียด</p>
        <span className="er-zoom">
          <button type="button" className="secondary" onClick={() => setZoom((z) => Math.max(0.5, Number((z - 0.15).toFixed(2))))} title="ย่อขนาด">-</button>
          <span>{Math.round(zoom * 100)}%</span>
          <button type="button" className="secondary" onClick={() => setZoom((z) => Math.min(1.4, Number((z + 0.15).toFixed(2))))} title="ขยายขนาด">+</button>
          <button type="button" className="secondary" onClick={() => setZoom(1)} title="ขนาดปกติ 100%">100%</button>
          <button type="button" className="secondary" onClick={() => setZoom(0.65)} title="ย่อดูภาพรวม 14 ตาราง">ภาพรวม</button>
        </span>
      </div>
      <p id="er-text-alternative" className="sr-only">โครงสร้างแบบข้อความ: อ่านชื่อ คอลัมน์ ชนิดข้อมูล และ Primary key ใน “ตารางที่ใช้งานได้” ความสัมพันธ์ของ Foreign key อยู่ในรายการใต้แผนภาพ</p>
      <div className="schema-graph-canvas">
        <svg
          style={{ width: `${diagramWidth * zoom}px`, height: `${diagramHeight * zoom}px`, minWidth: `${diagramWidth * zoom}px` }}
          role="img"
          aria-label="ER diagram แสดงตาราง คอลัมน์ และความสัมพันธ์"
          aria-describedby="er-text-alternative"
          viewBox={`0 0 ${diagramWidth} ${diagramHeight}`}
        >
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
            const y1 = from.y + 48 + Math.max(0, fromIndex) * ROW
            const y2 = to.y + 48 + Math.max(0, toIndex) * ROW
            const self = fromKey === toKey
            return <path key={index} className={self ? 'fk-edge fk-self' : 'fk-edge'} markerEnd="url(#fk-arrow)"
              d={edgePath(from, to, y1, y2)}>
              <title>{relation.from_table}.{relation.from_column} → {relation.to_table}.{relation.to_column}</title>
            </path>
          })}
          {tables.map((table) => {
            const key = tableKey(table, metadata.schema)
            const { x, y } = positions.get(key)
            const tHeight = tableHeight(table)
            return <g key={key} transform={`translate(${x}, ${y})`} className="er-table">
              <rect width={WIDTH} height={tHeight} rx="8" />
              <text x="14" y="25" className="er-title">{table.name}</text>
              <line x1="0" x2={WIDTH} y1="35" y2="35" />
              {table.columns.map((column, index) => <text key={column.name} x="14" y={52 + index * ROW}>
                {column.is_primary_key ? 'PK · ' : ''}{column.name} · {column.type}
              </text>)}
            </g>
          })}
        </svg>
      </div>
      <p className="muted small" style={{ marginTop: '12px' }}>PK = Primary key · ลูกศรจาก Foreign key ไปยังตารางที่อ้างอิง</p>
      {relationships.length > 0 && <ul className="relationship-list">
        {relationships.map((r, index) => <li key={index}>{r.from_table}.{r.from_column} → {r.to_table}.{r.to_column}</li>)}
      </ul>}
    </div>
  )
}
