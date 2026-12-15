// The memory store keeps one row per remembered fact so each can be versioned,
// cited and revoked on its own. The page shows those rows as the one document
// they add up to — a heading per section, a bullet per fact — and turns an
// edited document back into row-level writes, so editing a bullet keeps that
// row's history instead of replacing it with a new row.
//
// The document has fixed sections (称呼 / 关于我 / 偏好 / 口径约定 / 在做的事) and
// shows all of them as soon as it holds anything, so the reader always sees
// where a fact belongs. Several storage keys render under one section: rows
// written by older versions (scope, metric_definition, terminology, recent)
// keep their key and history but appear where the reader expects them.

export const SECTION_ORDER = ['称呼', '关于我', '偏好', '口径约定', '在做的事']
export const EMPTY_SECTION_NOTE = '还没有内容'

// Heading a new row is filed under when the user types below it.
export const SECTION_KEYS = {
  称呼: 'address',
  关于我: 'about',
  偏好: 'preference',
  口径约定: 'convention',
  在做的事: 'ongoing',
}

export const CATEGORY_SECTIONS = {
  address: '称呼',
  about: '关于我',
  preference: '偏好',
  convention: '口径约定',
  scope: '口径约定',
  metric_definition: '口径约定',
  terminology: '口径约定',
  ongoing: '在做的事',
  recent: '在做的事',
}

// Kept for callers that used the old name.
export const CATEGORY_LABELS = CATEGORY_SECTIONS

export const TEMPLATE = `## 称呼
- 例：叫我小罗

## 关于我
- 例：负责华东区和 CL，周报给 Lucy 看

## 偏好
- 例：金额一律用元（原表千元按 ×1000 换算）

## 口径约定
- 例：库存分配按 FEFO 原则

## 在做的事
- 例：在核对瑞明效期要求与可用库存，评估能否满足供应
`

export function sectionLabel(category) {
  return CATEGORY_SECTIONS[category] || category
}

export const categoryLabel = sectionLabel

function sectionRank(label) {
  const index = SECTION_ORDER.indexOf(label)
  return index === -1 ? SECTION_ORDER.length : index
}

export function sortEntries(entries) {
  return [...entries].sort(
    (left, right) =>
      sectionRank(sectionLabel(left.category)) - sectionRank(sectionLabel(right.category)) ||
      String(left.created_at).localeCompare(String(right.created_at)),
  )
}

// `placeholders` is for reading only: an empty section gets a one-line note.
// The text handed to the editor never carries it, because parse would turn the
// note into a memory.
export function compose(entries, { placeholders = false } = {}) {
  const sorted = sortEntries(entries)
  if (!sorted.length) return ''
  const rows = new Map()
  for (const entry of sorted) {
    const label = sectionLabel(entry.category)
    if (!rows.has(label)) rows.set(label, [])
    rows.get(label).push(entry)
  }
  const headings = [
    ...SECTION_ORDER,
    ...[...rows.keys()].filter((label) => !SECTION_ORDER.includes(label)),
  ]
  const lines = []
  for (const label of headings) {
    if (lines.length) lines.push('')
    lines.push(`## ${label}`)
    const section = rows.get(label) || []
    if (!section.length) {
      if (placeholders) lines.push(`_${EMPTY_SECTION_NOTE}_`)
      continue
    }
    for (const entry of section) {
      const [first, ...rest] = entry.content.split('\n')
      lines.push(`- ${first}`)
      lines.push(...rest.map((line) => `  ${line.trim()}`))
    }
  }
  return lines.join('\n') + '\n'
}

// A bullet opens an item; an indented line continues the one above it. Text
// outside any heading lands in 偏好, which is what the write API defaults to.
export function parse(markdown) {
  const items = []
  let category = SECTION_KEYS.偏好
  for (const raw of String(markdown).split('\n')) {
    const heading = raw.match(/^#{1,4}\s+(.+?)\s*$/)
    if (heading) {
      const title = heading[1].replace(/\s*#+\s*$/, '')
      category = SECTION_KEYS[title] || title.slice(0, 64)
      continue
    }
    const bullet = raw.match(/^\s{0,3}[-*]\s+(.+?)\s*$/)
    if (bullet) {
      items.push({ category, content: bullet[1] })
      continue
    }
    const text = raw.trim()
    if (!text) continue
    if (items.length && /^\s{2,}/.test(raw)) items[items.length - 1].content += '\n' + text
    else items.push({ category, content: text })
  }
  return items.filter((item) => item.content)
}

// Matching a bullet back to its row is what decides whether an edit keeps that
// row's history or starts a new row. Untouched text claims its own row first, so
// reordering a section rewrites nothing; whatever is left over is matched by
// position within its section, which is how an edit in place stays an edit.
// Rows are pooled by section, not by storage key: a legacy `scope` row edited
// under 口径约定 is updated in place and keeps its key and history.
//
// The one thing position cannot tell apart is deleting one bullet and adding an
// unrelated one — that reads as an edit, and the deleted text ends up in the new
// row's version history rather than in a revoked row. The document still says
// exactly what the user typed, so this is a bookkeeping cost, not a wrong answer.
export function reconcile(wanted, existing) {
  const pools = new Map()
  for (const entry of existing) {
    const section = sectionLabel(entry.category)
    if (!pools.has(section)) pools.set(section, [])
    pools.get(section).push(entry)
  }
  const claimed = new Set()
  const matches = new Map()
  for (const item of wanted) {
    const same = (pools.get(sectionLabel(item.category)) || []).find(
      (entry) => !claimed.has(entry.id) && entry.content === item.content,
    )
    if (same) {
      claimed.add(same.id)
      matches.set(item, same)
    }
  }
  const plan = { create: [], update: [], revoke: [] }
  for (const item of wanted) {
    if (matches.has(item)) continue
    const free = (pools.get(sectionLabel(item.category)) || []).find((entry) => !claimed.has(entry.id))
    if (!free) {
      plan.create.push(item)
      continue
    }
    claimed.add(free.id)
    plan.update.push({ entry: free, content: item.content })
  }
  plan.revoke.push(...existing.filter((entry) => !claimed.has(entry.id)))
  return plan
}
