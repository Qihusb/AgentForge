import { expect, it } from 'vitest'
import { normalizeSearchSettings } from './services/settings'

it('补齐旧版配置并保留明确的 false', () => {
  const settings = normalizeSearchSettings({ mode: 'hybrid', rerank: false, topK: 7 })
  expect(settings).toMatchObject({ mode: 'hybrid', rerank: false, topK: 7, allowFallback: true })
})

it('拒绝非法默认值并返回独立配置', () => {
  const first = normalizeSearchSettings({ mode: 'invalid', topK: 0 })
  const second = normalizeSearchSettings({})
  first.path = 'src'
  expect(first.mode).toBe('auto')
  expect(first.topK).toBe(5)
  expect(second.path).toBe('')
  expect(second.rerank).toBe(false)
})
