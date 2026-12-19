// @vitest-environment jsdom
import { expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import AgentTimeline from './components/AgentTimeline.vue'

it('merges start and completion and displays observable retrieval metadata', () => {
  const wrapper = mount(AgentTimeline, { props: { status: 'completed', events: [
    { type: 'tool.started', name: 'retrieve_knowledge', call_id: '1', step: 1 },
    { type: 'tool.completed', name: 'retrieve_knowledge', call_id: '1', step: 1, status: 'success', duration_ms: 25, actual_mode: 'bm25', actual_rerank: false, top_k: 5, result_count: 2, fallback_reason: '向量不可用' },
  ] } })
  expect(wrapper.findAll('li')).toHaveLength(1)
  expect(wrapper.get('details').attributes('open')).toBeUndefined()
  expect(wrapper.get('summary').text()).toContain('1 步')
  expect(wrapper.text()).toContain('retrieve_knowledge')
  expect(wrapper.text()).toContain('success')
  expect(wrapper.text()).toContain('25 ms')
  expect(wrapper.text()).toContain('bm25')
  expect(wrapper.text()).toContain('2 条结果')
  expect(wrapper.text()).toContain('向量不可用')
})
