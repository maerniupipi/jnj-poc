import { formatChartCell } from './analysisCharts.js'

export function splitAnswerTables(html) {
  if (!html.includes('<table') || typeof DOMParser === 'undefined') return { html, tables: [] }
  const page = new DOMParser().parseFromString('<template>' + html + '</template>', 'text/html')
  const fragment = page.querySelector('template')
  const tables = []
  for (const table of fragment.content.querySelectorAll('table')) {
    if (!fragment.content.contains(table)) continue
    const rows = [...table.rows]
    if (!rows.length) continue
    const heading = rows[0]
    const hasHead = Boolean(heading.querySelector('th'))
    const read = row => [...row.cells].map(cell => cell.textContent.trim())
    const columns = hasHead ? read(heading) : [...heading.cells].map((_, i) => '列 ' + (i + 1))
    const body = (hasHead ? rows.slice(1) : rows).map(read)
    const block = table.closest('.table-wrap') || table
    tables.push({
      data: { columns, rows: body, row_count: body.length },
      html: block.outerHTML,
      hasLinks: Boolean(table.querySelector('a')),
    })
    block.remove()
  }
  return { html: fragment.innerHTML, tables }
}

function comparable(value) {
  const text = String(value ?? '').normalize('NFKC').trim()
  if (/^(?:[-—–]|null(?:\s*\(.*\))?|暂无数据|无数据)?$/i.test(text)) return null
  const number = text.replaceAll(',', '')
  if (/^[+-]?\d+(?:\.\d+)?%?$/.test(number)) {
    return number.endsWith('%') ? Number(number.slice(0, -1)) + '%' : String(Number(number))
  }
  return text
}

// A narrative table may translate column names and sort the same facts differently.
// Only fold it into a plot when every displayed row and value agrees.
export function sameAnswerTable(table, data) {
  if (!data?.columns?.length || table.hasLinks || !data.rows?.length ||
      table.data.columns.length !== data.columns.length || table.data.rows.length !== data.rows.length ||
      data.preview_truncated || data.query_truncated) return false
  if (!table.data.columns.some((name, index) => name === data.columns[index])) return false
  const keys = (rows, format) => rows.map(row => JSON.stringify(row.map((value, i) =>
    i === 0 ? String(value ?? '').trim() : comparable(format(value, i))
  ))).sort()
  const left = keys(table.data.rows, value => value)
  const right = keys(data.rows, (value, i) => formatChartCell(value, data.columns[i], data))
  return left.every((value, i) => value === right[i])
}
