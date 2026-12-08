const OFFSET_SUFFIX = /(?:Z|[+-]\d{2}:?\d{2})$/i
const TIME_WITHOUT_OFFSET = /^\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}/

export function parseInstant(value) {
  if (value instanceof Date) return value
  const text = String(value ?? '').trim()
  const normalized = TIME_WITHOUT_OFFSET.test(text) && !OFFSET_SUFFIX.test(text) ? `${text}Z` : text
  return new Date(normalized)
}
