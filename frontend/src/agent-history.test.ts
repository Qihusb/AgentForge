import { describe, expect, it } from 'vitest'
import { recentAgentHistory } from './services/agent'

describe('recentAgentHistory', () => {
  it('keeps prior user and assistant turns without interrupted messages', () => {
    const history = recentAgentHistory([
      { role: 'user', content: '分析混合检索' },
      { role: 'assistant', content: '使用 RRF' },
      { role: 'assistant', content: '中断内容', interrupted: true },
    ])
    expect(history).toEqual([{ role: 'user', content: '分析混合检索' }, { role: 'assistant', content: '使用 RRF' }])
  })
  it('limits the most recent history', () => {
    const messages = Array.from({ length: 25 }, (_, i) => ({ role: 'user' as const, content: String(i) }))
    expect(recentAgentHistory(messages)).toHaveLength(20)
    expect(recentAgentHistory(messages)[0].content).toBe('5')
  })
})
