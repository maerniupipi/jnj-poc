export const TOOL_PARAMETER_TYPES = [
  'STRING', 'NUMBER', 'BOOL', 'OBJECT',
  'LIST<String>', 'LIST<Number>', 'LIST<Bool>', 'LIST<Object>',
]

export const REGISTER_SOURCE_LABELS = {
  workflow: '工作流',
  lab: '子智能体',
  third_party: '第三方接口',
}

export function newToolParameter(name = '', type = 'STRING', required = false) {
  return { name, type, description: '', required, children: [] }
}

export function defaultParameters(sourceType) {
  if (sourceType === 'workflow') return [newToolParameter('input', 'STRING')]
  if (sourceType === 'lab') return [
    newToolParameter('content', 'STRING', true),
    newToolParameter('features', 'OBJECT'),
  ]
  return []
}

export function cleanParameters(parameters) {
  return parameters.map(item => ({
    name: item.name.trim(),
    type: item.type,
    description: (item.description || '').trim(),
    required: Boolean(item.required),
    children: ['OBJECT', 'LIST<Object>'].includes(item.type) ? cleanParameters(item.children || []) : [],
  }))
}

export function parameterTypeLabel(type) {
  return type
}
