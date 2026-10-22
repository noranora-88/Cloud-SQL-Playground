import { useLayoutEffect, useRef, useState } from 'react'
import { GAP, WIDTH, edgePath, tableKey, relationshipKey } from '../lib/graph.js'

const ROW = 24
const columnsPerRow = 2
const V_GAP = 32

export default function SchemaGraph({ metadata, selectedTable = null, onSelectTable = null }) {
  const [zoom, setZoom] = useState(1)
  const [fitToView, setFitToView] = useState(false)
  const canvasRef = useRef(null)
  const [canvasSize, setCanvasSize] = useState({ width: 0, height: 360 })
  const tables = metadata?.tables ?? []

  useLayoutEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const measure = () => {
      const width = canvas.clientWidth
      const height = parseFloat(getComputedStyle(canvas).maxHeight) || 360
      setCanvasSize((previous) => previous.width === width && previous.height === height
        ? previous : { width, height })
    }
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(canvas)
    return () => observer.disconnect()
  }, [tables.length > 0])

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
  const fitZoom = canvasSize.width > 0
    ? Math.min(1, (canvasSize.width - 1) / diagramWidth, (canvasSize.height - 1) / diagramHeight)
    : 1
  const displayZoom = fitToView ? fitZoom : zoom

  useLayoutEffect(() => {
    if (fitToView && canvasRef.current) {
      canvasRef.current.scrollLeft = 0
      canvasRef.current.scrollTop = 0
    }
  }, [fitToView, displayZoom])

  if (!tables.length) return <p className="muted">นำเข้าชุดข้อมูลเพื่อดูแผนภาพความสัมพันธ์</p>

  const changeZoom = (step) => {
    setZoom(Math.min(1.4, Math.max(Math.min(0.1, displayZoom), Number((displayZoom + step).toFixed(2)))))
    setFitToView(false)
  }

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
    <div className="schema-graph">
      <div className="schema-graph-header">
        <p className="muted small">ตารางทั้งหมด ({tables.length}) · คลิกตารางในแผนภาพเพื่อดูรายละเอียดในแถบด้านซ้าย</p>
        <span className="er-zoom">
          <button type="button" className="secondary" onClick={() => changeZoom(-0.15)} title="ย่อขนาด">-</button>
          <span>{Math.round(displayZoom * 100)}%</span>
          <button type="button" className="secondary" onClick={() => changeZoom(0.15)} title="ขยายขนาด">+</button>
          <button type="button" className="secondary" onClick={() => { setZoom(1); setFitToView(false) }} aria-pressed={!fitToView && zoom === 1} title="ขนาดปกติ 100%">100%</button>
          <button type="button" className="secondary" style={{ whiteSpace: 'nowrap' }} onClick={() => setFitToView(true)} aria-pressed={fitToView} title="ปรับแผนภาพทั้งหมดให้พอดีกับพื้นที่">ภาพรวม</button>
        </span>
      </div>
      <p id="er-text-alternative" className="sr-only">โครงสร้างแบบข้อความ: อ่านชื่อ คอลัมน์ ชนิดข้อมูล และ Primary key ใน “ตารางที่ใช้งานได้” ความสัมพันธ์ของ Foreign key อยู่ในรายการใต้แผนภาพ</p>
      <div className="er-canvas" style={{ overflow: 'auto' }} ref={canvasRef} role="region" aria-label="เลื่อนแผนภาพ ER" tabIndex={0}>
      <svg
        style={{ width: `${diagramWidth * displayZoom}px`, height: `${diagramHeight * displayZoom}px`, minWidth: `${diagramWidth * displayZoom}px` }}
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
          const isConnected = Boolean(selectedTable && (fromKey === selectedTable || toKey === selectedTable))
          return <path
            key={index}
            className={self ? 'fk-edge fk-self' : 'fk-edge'}
            markerEnd="url(#fk-arrow)"
            d={edgePath(from, to, y1, y2)}
            style={isConnected ? { stroke: 'var(--accent, #2563eb)', strokeWidth: 3 } : undefined}
          >
            <title>{`${relation.from_table}.${relation.from_column} → ${relation.to_table}.${relation.to_column}`}</title>
          </path>
        })}
        {tables.map((table) => {
          const key = tableKey(table, metadata.schema)
          const { x, y } = positions.get(key)
          const tHeight = tableHeight(table)
          const isSelected = selectedTable === key
          const duplicateName = tables.some((other) => other !== table && other.name === table.name)
          return <g
            key={key}
            transform={`translate(${x}, ${y})`}
            className={`er-table${isSelected ? ' selected' : ''}`}
            role="button"
            tabIndex={0}
            aria-label={`เลือกตาราง ${table.name}${duplicateName ? ` (${table.schema ?? metadata.schema})` : ''}`}
            aria-pressed={isSelected}
            onClick={() => onSelectTable?.(key)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault()
                onSelectTable?.(key)
              }
            }}
            style={{ cursor: 'pointer' }}
          >
            <rect
              width={WIDTH}
              height={tHeight}
              rx="8"
              style={{
                stroke: isSelected ? 'var(--accent, #2563eb)' : '#cbd5e1',
                strokeWidth: isSelected ? 2.5 : 1,
                filter: isSelected ? 'drop-shadow(0 4px 10px rgba(37,99,235,0.22))' : undefined,
                transition: 'stroke 0.15s, stroke-width 0.15s',
              }}
            />
            <text
              x="14"
              y="25"
              className="er-title"
              style={{ fill: isSelected ? 'var(--accent, #2563eb)' : '#0f172a' }}
            >
              {table.name}{isSelected ? ' (เลือกอยู่)' : ''}
            </text>
            <line x1="0" x2={WIDTH} y1="35" y2="35" style={{ stroke: isSelected ? '#93c5fd' : '#e2e8f0' }} />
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
