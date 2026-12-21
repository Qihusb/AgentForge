export type SearchSettings = { path: string; language: string; mode: string; topK: number; rerank: boolean; allowFallback: boolean }

export const SYSTEM_SEARCH_DEFAULTS: SearchSettings = { path: '', language: '', mode: 'auto', topK: 5, rerank: false, allowFallback: true }

export function normalizeSearchSettings(value: unknown, defaults: SearchSettings = SYSTEM_SEARCH_DEFAULTS): SearchSettings {
  const input = value && typeof value === 'object' && !Array.isArray(value) ? value as Partial<SearchSettings> : {}
  const modes = ['auto', 'bm25', 'vector', 'hybrid']
  return {
    path: typeof input.path === 'string' ? input.path : defaults.path,
    language: typeof input.language === 'string' && ['', 'python', 'markdown', 'api', 'javascript', 'typescript', 'vue', 'java', 'c', 'cpp'].includes(input.language) ? input.language : defaults.language,
    mode: typeof input.mode === 'string' && modes.includes(input.mode) ? input.mode : defaults.mode,
    topK: Number.isInteger(input.topK) && input.topK! >= 1 && input.topK! <= 20 ? input.topK! : defaults.topK,
    rerank: typeof input.rerank === 'boolean' ? input.rerank : defaults.rerank,
    allowFallback: typeof input.allowFallback === 'boolean' ? input.allowFallback : defaults.allowFallback,
  }
}
