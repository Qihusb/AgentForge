// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import App from './App.vue'

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })

it('修改全局默认值不覆盖旧会话，新的项目草稿继承新默认值', async () => {
  localStorage.setItem('agentforge.chats', JSON.stringify([
    { id: 'a', title: '会话A', projectId: 'p', updated: 2, messages: [], searchSettings: { path: '', language: '', mode: 'bm25', topK: 5, rerank: false, allowFallback: false } },
    { id: 'b', title: '会话B', projectId: 'p', updated: 1, messages: [], searchSettings: { path: '', language: '', mode: 'hybrid', topK: 5, rerank: true, allowFallback: true } },
  ]))
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} unobserve() {} })
  Object.defineProperty(window, 'matchMedia', { configurable: true, value: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
  vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ ok: true, json: async () =>
    url === '/api/models' ? { models: ['m'], default: 'm' } :
    url === '/api/projects' ? [{ id: 'p', name: '项目', status: 'ready' }] :
    url === '/api/conversations/import' ? { conversations: [] } : { files: [] } })))
  const wrapper = mount(App)
  await flushPromises()
  const selectChat = async (title: string) => {
    await wrapper.findAll('.recent-group .chat-title').find(button => button.text() === title)!.trigger('click')
    await flushPromises()
  }
  await selectChat('会话A')
  const currentMode = () => wrapper.findAll('.search-settings select')[1].element as HTMLSelectElement
  expect(currentMode().value).toBe('bm25')
  await wrapper.get('.profile').trigger('click')
  await wrapper.findAll('.settings-nav button')[2].trigger('click')
  await wrapper.findAll('.search-defaults select')[1].setValue('vector')
  await wrapper.get('.search-save-row button').trigger('click')
  await wrapper.get('button[aria-label="关闭设置"]').trigger('click')
  expect(currentMode().value).toBe('bm25')
  await selectChat('会话B')
  expect(currentMode().value).toBe('hybrid')
  await wrapper.get('.new-chat').trigger('click')
  await wrapper.get('.add-trigger').trigger('click')
  await wrapper.get('.add-project-list button').trigger('click')
  expect(currentMode().value).toBe('vector')
  wrapper.unmount()
})
