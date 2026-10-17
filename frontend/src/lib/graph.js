// Geometry of the ER diagram (components/SchemaGraph.jsx): table boxes sit on a two-column grid.
export const WIDTH = 280
export const GAP = 100

// Display names can collide: a private identifier may contain dots literally.
export function tableKey(table, defaultSchema = '') {
  return JSON.stringify([table.schema ?? defaultSchema, table.table_name ?? table.name])
}

export function relationshipKey(relation, side, metadata) {
  const schema = relation[`${side}_schema`]
  if (schema !== undefined) {
    return tableKey({ schema, name: relation[`${side}_table_name`] ?? relation[`${side}_table`] })
  }
  // Older metadata has only display names. Do not invent an endpoint if ambiguous.
  const matches = (metadata.tables ?? []).filter((table) => table.name === relation[`${side}_table`])
  return matches.length === 1 ? tableKey(matches[0], metadata.schema) : null
}

// SVG path of one foreign-key edge. ``from`` and ``to`` are the top-left corners of the two table
// boxes; y1 and y2 are the heights of the two column rows the edge joins.
export function edgePath(from, to, y1, y2) {
  if (from.x === to.x) {
    // The same table (a self reference) or two tables in one grid column: leave and come back on
    // the right side, through the gap between the columns, so the line does not cross a box.
    const x = from.x + WIDTH
    const self = from.y === to.y
    const reach = self ? 46 : 36
    const endY = self && y1 === y2 ? y2 + 14 : y2
    return `M${x},${y1} C${x + reach},${y1} ${x + reach},${endY} ${x},${endY}`
  }
  const x1 = from.x + (from.x < to.x ? WIDTH : 0)
  const x2 = to.x + (from.x < to.x ? 0 : WIDTH)
  const bend = (x1 + x2) / 2
  return `M${x1},${y1} C${bend},${y1} ${bend},${y2} ${x2},${y2}`
}
