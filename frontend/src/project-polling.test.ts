// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import App from './App.vue'
import KnowledgePanel from './KnowledgePanel.vue'

class ResizeObserverMock { observe() {} disconnect() {} unobserve() {} }
async function settle() { for (let i = 0; i < 15; i++) await Promise.resolve(); await nextTick() }
beforeEach(() => {
  vi.useFakeTimers()
  localStorage.clear()
  vi.stubGlobal('ResizeObserver', ResizeObserverMock)
  Object.defineProperty(window, 'matchMedia', { configurable: true, value: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
})
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

it.each(['ready', 'failed'])('索引进入 %s 后停止轮询', async finalStatus => {
  let calls = 0
  const fetchMock = vi.fn(async (url: string) => ({ ok: true, json: async () => {
    if (url === '/api/projects') { calls++; return [{ id: 'p', name: '项目', status: calls === 1 ? 'indexing' : finalStatus }] }
    if (url === '/api/models') return { models: [], default: '' }
    if (url === '/api/conversations/import') return { conversations: [] }
    return { id: 'p', files: [] }
  } }))
  vi.stubGlobal('fetch', fetchMock)
  const wrapper = mount(App)
  await settle()
  expect(calls).toBe(1)
  await vi.advanceTimersByTimeAsync(2000)
  await settle()
  expect(calls).toBe(2)
  await vi.advanceTimersByTimeAsync(10000)
  await settle()
  expect(calls).toBe(2)
  wrapper.unmount()
})

it('项目进度变化不刷新文件列表，更新时间或项目变化时刷新', async () => {
  const fetchMock = vi.fn(async () => ({ ok: true, json: async () => ({ id: 'p', files: [{ path: 'a.py', indexed: true }] }) }))
  vi.stubGlobal('fetch', fetchMock)
  const project = { id: 'p', name: '项目', status: 'indexing', updated: 'old', error: null, processed: 1 }
  const wrapper = mount(KnowledgePanel, { props: { project, source: null, wrapPreview: false, previewFontSize: 12 } })
  await settle()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  await wrapper.setProps({ project: { ...project, processed: 2 } })
  await settle()
  expect(fetchMock).toHaveBeenCalledTimes(1)
  await wrapper.setProps({ project: { ...project, status: 'ready', updated: 'new' } })
  await settle()
  expect(fetchMock).toHaveBeenCalledTimes(2)
  wrapper.unmount()
})
