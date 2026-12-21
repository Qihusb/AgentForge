// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import App from './App.vue'

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })

it('旧版 rag 项目会话通过 Agent 执行，保存工具事件和参考资料', async () => {
  localStorage.setItem('agentforge.chats', JSON.stringify([{ id: 'pchat', title: '旧会话', projectId: 'p', mode: 'rag', updated: 1, messages: [] }]))
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
  Object.defineProperty(window, 'matchMedia', { configurable: true, value: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
  const requests: string[] = []
  const payloads: Record<string, unknown>[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    requests.push(url)
    if (url === '/api/agent/read-only/runs' && init?.body) payloads.push(JSON.parse(String(init.body)))
    const body = url === '/api/models' ? { models: ['m'], default: 'm' } :
      url === '/api/projects' ? [{ id: 'p', name: '项目', status: 'ready' }] :
      url === '/api/conversations/import' ? { conversations: [] } :
      url === '/api/agent/read-only/runs' ? { id: 'r1', status: 'running' } :
      url === '/api/agent/read-only/runs/r1' ? { id: 'r1', status: 'completed', answer: '实际结果', events: [{ type: 'tool.completed', name: 'read_file', step: 1, call_id: 'c', status: 'success' }], sources: [{ path: 'a.py', start_line: 1, end_line: 1, text: 'pass' }] } :
      { files: [] }
    return { ok: true, json: async () => body }
  }))
  const wrapper = mount(App)
  await flushPromises()
  await wrapper.get('textarea[aria-label="消息"]').setValue('解释项目')
  await wrapper.get('form.composer').trigger('submit')
  await flushPromises()
  expect(requests).toContain('/api/agent/read-only/runs')
  expect(payloads[0].retrieval).toMatchObject({ mode: 'auto', top_k: 5, rerank: false, allow_fallback: true })
  expect(payloads[0].options).toMatchObject({ max_steps: 8, max_tool_calls: 15 })
  expect(requests.some(url => url.includes('/search/stream'))).toBe(false)
  expect(wrapper.text()).toContain('实际结果')
  expect(wrapper.text()).toContain('a.py')
  expect(wrapper.text()).toContain('read_file')
  expect(wrapper.find('select[aria-label="会话模式"]').exists()).toBe(false)
  wrapper.unmount()
})

it('未绑定项目的会话保留流式聊天且不调用项目工具', async () => {
  localStorage.setItem('agentforge.chats', JSON.stringify([{ id: 'plain', title: '普通会话', updated: 1, messages: [] }]))
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
  Object.defineProperty(window, 'matchMedia', { configurable: true, value: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
  const requests: string[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    requests.push(url)
    if (url === '/api/chat/stream') {
      let sent = false
      return { ok: true, body: { getReader: () => ({
        read: async () => { if (sent) return { done: true }; sent = true; return { done: false, value: new TextEncoder().encode('data: {"type":"delta","content":"普通回答"}\n\ndata: {"type":"done"}\n\n') } },
        cancel: async () => {}, releaseLock: () => {},
      }) } }
    }
    return { ok: true, json: async () => url === '/api/models' ? { models: ['m'], default: 'm' } :
      url === '/api/projects' ? [] : url === '/api/conversations/import' ? { conversations: [] } : {} }
  }))
  const wrapper = mount(App)
  await flushPromises()
  await wrapper.get('textarea[aria-label="消息"]').setValue('解释函数')
  await wrapper.get('form.composer').trigger('submit')
  await flushPromises()
  expect(requests).toContain('/api/chat/stream')
  expect(requests).not.toContain('/api/agent/read-only/runs')
  expect(wrapper.text()).toContain('普通回答')
  wrapper.unmount()
})
