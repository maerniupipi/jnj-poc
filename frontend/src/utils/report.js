export function decorateAnswerTables(html) {
  if (typeof DOMParser === 'undefined') return String(html || '')
  const document = new DOMParser().parseFromString(`<template>${html || ''}</template>`, 'text/html')
  const template = document.querySelector('template')
  for (const table of template.content.querySelectorAll('table')) {
    const toolbar = document.createElement('div')
    toolbar.className = 'answer-table-actions'
    const label = document.createElement('span')
    label.textContent = '数据表'
    toolbar.appendChild(label)
    table.before(toolbar)
  }
  return template.innerHTML
}
