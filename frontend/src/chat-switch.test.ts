// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import App from './App.vue'
class ResizeObserverMock { observe() {} disconnect() {} unobserve() {} }
describe('会话切换', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('agentforge.chats', JSON.stringify([
      { id: 'project-chat', title: '项目会话', projectId: 'p1', updated: 1, messages: [{ role: 'user', content: '项目问题' }, { role: 'assistant', content: '项目回答' }] },
      { id: 'normal-chat', title: '普通会话', updated: 2, messages: [{ role: 'user', content: '普通问题' }, { role: 'assistant', content: '普通回答' }] },
    ]))
    vi.stubGlobal('ResizeObserver', ResizeObserverMock)
    vi.stubGlobal('fetch', vi.fn(async (url: string) => ({ ok: true, json: async () => url === '/api/models' ? { models: ['m'], default: 'm' } : url === '/api/projects' ? [{ id: 'p1', name: '测试项目', status: 'ready' }] : { id: 'p1', files: [] } })))
    Object.defineProperty(window, 'matchMedia', { writable: true, value: () => ({ matches: false, addEventListener() {}, removeEventListener() {} }) })
  })
  afterEach(() => { vi.unstubAllGlobals(); localStorage.clear() })
  it('多次切换普通会话与项目会话，并在悬停时保持稳定', async () => {
    const wrapper = mount(App, { attachTo: document.body })
    await flushPromises()
    const findRecent = (title: string) => wrapper.findAll('.recent-group .chat-title').find(item => item.text() === title)!
    for (let i = 0; i < 4; i++) {
      await findRecent('普通会话').trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('普通回答')
      const projectRow = findRecent('项目会话')
      projectRow.element.parentElement!.dispatchEvent(new MouseEvent('mouseenter'))
      await projectRow.trigger('click')
      await flushPromises()
      expect(wrapper.text()).toContain('项目回答')
      expect(wrapper.text()).toContain('测试项目')
      expect(wrapper.find('.composer-context-project').text()).toBe('测试项目')
      expect(wrapper.find('select[aria-label="会话模式"]').exists()).toBe(false)
    }
    wrapper.unmount()
  })

  it('在统一输入框中选择项目、调整检索设置，并可取消项目', async () => {
    const wrapper = mount(App, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('.new-chat').trigger('click')
    await wrapper.get('.add-trigger').trigger('click')
    await wrapper.get('.add-project-list button').trigger('click')
    expect(wrapper.get('.composer-context-project').text()).toBe('测试项目')
    expect(wrapper.find('select[aria-label="会话模式"]').exists()).toBe(false)
    expect(wrapper.find('.search-settings select option[value="auto"]').exists()).toBe(true)
    expect(wrapper.find('.search-settings').exists()).toBe(true)
    await wrapper.get('button[aria-label="取消当前项目"]').trigger('click')
    expect(wrapper.find('.composer-context').exists()).toBe(false)
    wrapper.unmount()
  })
})
