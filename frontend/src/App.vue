<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import KnowledgePanel, { type Project } from './KnowledgePanel.vue'
import ChatRow from './ChatRow.vue'
import ConversationMenu from './ConversationMenu.vue'
import ProgressLog, { type ProgressStage } from './ProgressLog.vue'
import MessageAction from './MessageAction.vue'
import UserMessage from './UserMessage.vue'
import HelpTip from './HelpTip.vue'
import AgentTimeline from './components/AgentTimeline.vue'
import agentforgeMark from './assets/agentforge-mark.svg'
import { runReadOnlyAgent, recentAgentHistory, type AgentEvent } from './services/agent'
import { normalizeSearchSettings, type SearchSettings } from './services/settings'

const markdown = new MarkdownIt({ html: false, linkify: true, breaks: true })
function renderMarkdown(content: string, sources: Source[] = []) {
  const container = document.createElement('div')
  container.innerHTML = DOMPurify.sanitize(markdown.render(content))
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT)
  const nodes: Text[] = []
  while (walker.nextNode()) nodes.push(walker.currentNode as Text)
  for (const node of nodes) {
    if (node.parentElement?.closest('pre,code,a,button')) continue
    const text = node.data
    const pattern = /\[(\d+)\]/g
    let match: RegExpExecArray | null; let last = 0
    const fragment = document.createDocumentFragment()
    while ((match = pattern.exec(text))) {
      const index = Number(match[1]) - 1
      if (index < 0 || index >= sources.length) continue
      fragment.append(text.slice(last, match.index))
      const button = document.createElement('button')
      button.type = 'button'; button.className = 'citation'; button.dataset.citation = String(index); button.textContent = match[0]
      fragment.append(button); last = match.index + match[0].length
    }
    if (last) { fragment.append(text.slice(last)); node.replaceWith(fragment) }
  }
  return container.innerHTML
}
function handleCitation(event: MouseEvent, sources: Source[] = []) {
  const target = event.target as HTMLElement
  const button = target.closest<HTMLElement>('[data-citation]')
  if (button) { const source = sources[Number(button.dataset.citation)]; if (source) openSource(source) }
}

type Source = { path: string; start_line: number; end_line: number; text: string; score?: number }
type Message = { role: 'user' | 'assistant'; content: string; sources?: Source[]; elapsedSeconds?: number; createdAt?: number; retrievalProgress?: ProgressStage[]; interrupted?: boolean; agentEvents?: AgentEvent[]; agentStatus?: string; runId?: string }
type Conversation = { mode?: 'rag' | 'agent'; searchSettings?: SearchSettings; id: string; title: string; messages: Message[]; updated: number; projectId?: string; pinned?: boolean }
type Theme = 'light' | 'dark' | 'system'
const storage = {
  read<T>(key: string, fallback: T): T { try { const value = localStorage.getItem(key); return value ? JSON.parse(value) as T : fallback } catch { return fallback } },
  write(key: string, value: unknown) { try { localStorage.setItem(key, JSON.stringify(value)) } catch { /* Storage may be unavailable. */ } },
}
const conversations = ref<Conversation[]>(storage.read('agentforge.chats', []))
const activeId = ref<string | null>(conversations.value[0]?.id ?? null)
const active = computed(() => conversations.value.find(c => c.id === activeId.value))
const theme = ref<Theme>(storage.read('agentforge.theme', 'system'))
const temperature = ref<number>(storage.read('agentforge.temperature', 0.7))
const maxTokens = ref<number>(storage.read('agentforge.maxTokens', 2048))
const maxAgentSteps = ref<number>(storage.read('agentforge.maxAgentSteps', 8))
const maxToolCalls = ref<number>(storage.read('agentforge.maxToolCalls', 15))
const input = ref('')
const draftMode = ref<'rag' | 'agent'>('rag')
const agentEvents = ref<AgentEvent[]>([])
const agentStatus = ref('')
const copiedMessage = ref<string | null>(null)
const editingIndex = ref<number | null>(null)
const editText = ref('')
const lastUserIndex = computed(() => { const messages = active.value?.messages || []; for (let i = messages.length - 1; i >= 0; i--) if (messages[i].role === 'user') return i; return -1 })
function startEdit(index: number) { if (loading.value || index !== lastUserIndex.value || !active.value) return; editingIndex.value = index; editText.value = active.value.messages[index].content }
function submitEdit() { if (editingIndex.value === null || !editText.value.trim() || loading.value) return; const index = editingIndex.value; const value = editText.value; editingIndex.value = null; void send({ index, value }) }

async function copyMessage(content: string, key: string) {
  try { await navigator.clipboard.writeText(content); copiedMessage.value = key; setTimeout(() => { if (copiedMessage.value === key) copiedMessage.value = null }, 2000) }
  catch { error.value = '复制失败，请检查浏览器的剪贴板权限。' }
}
function messageTime(timestamp: number) { return new Date(timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }
const model = ref('')
const models = ref<string[]>([])
const modelNames = ref<Record<string, string>>({})
const modelName = (id: string) => modelNames.value[id] || id
const modelMenuOpen = ref(false)
const modelPicker = ref<HTMLElement | null>(null)
const searchSettings = ref<HTMLDetailsElement | null>(null)
const modelTrigger = ref<HTMLButtonElement | null>(null)
const error = ref('')
const loading = ref(false)
const sidebarOpen = ref(false)
const sidebarCollapsed = ref(false)
const collapsedProjects = ref<Record<string, boolean>>({})
function toggleProject(id: string) {
  if (loading.value) return
  collapsedProjects.value[id] = !collapsedProjects.value[id]
  if (!collapsedProjects.value[id] && currentProject.value?.id !== id) selectProject(id)
}
const sidebarWidth = ref<number>(Math.min(440, Math.max(200, Number(storage.read('agentforge.sidebarWidth', 258)) || 258)))
let resizingSidebar = false
function resizeSidebar(event: PointerEvent) {
  if (!resizingSidebar) return
  const reserved = window.innerWidth > 900 && currentProject.value && showKnowledge.value ? knowledgeWidth.value : 0
  const max = Math.max(200, Math.min(440, window.innerWidth - reserved - 280))
  sidebarWidth.value = Math.max(200, Math.min(max, event.clientX))
}
function stopSidebarResize() {
  if (!resizingSidebar) return
  resizingSidebar = false
  document.body.classList.remove('resizing-knowledge')
  window.removeEventListener('pointermove', resizeSidebar)
  window.removeEventListener('pointerup', stopSidebarResize)
  window.removeEventListener('pointercancel', stopSidebarResize)
  storage.write('agentforge.sidebarWidth', sidebarWidth.value)
}
function startSidebarResize(event: PointerEvent) {
  if (event.button !== 0) return
  event.preventDefault()
  resizingSidebar = true
  document.body.classList.add('resizing-knowledge')
  window.addEventListener('pointermove', resizeSidebar)
  window.addEventListener('pointerup', stopSidebarResize)
  window.addEventListener('pointercancel', stopSidebarResize)
}
function resizeSidebarKey(event: KeyboardEvent) {
  if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault()
  const reserved = window.innerWidth > 900 && currentProject.value && showKnowledge.value ? knowledgeWidth.value : 0
  const max = Math.max(200, Math.min(440, window.innerWidth - reserved - 280))
  sidebarWidth.value = Math.max(200, Math.min(max, sidebarWidth.value + (event.key === 'ArrowRight' ? 20 : -20)))
  storage.write('agentforge.sidebarWidth', sidebarWidth.value)
}
const activeAnchor = ref(0)
const hiddenAnchorPreview = ref<number | null>(null)
const userAnchors = computed(() => {
  const messages = active.value?.messages ?? []
  return messages.map((message, index) => ({
    message,
    index,
    reply: messages[index + 1]?.role === 'assistant' ? messages[index + 1].content : '',
  })).filter(item => item.message.role === 'user')
})
function toggleSidebar() {
  if (window.matchMedia('(max-width: 700px)').matches) sidebarOpen.value = !sidebarOpen.value
  else sidebarCollapsed.value = !sidebarCollapsed.value
}
function jumpToMessage(index: number) {
  const el = chatScroll.value
  const target = el?.querySelector<HTMLElement>(`[data-message-index="${index}"]`)
  if (!el || !target) return
  followBottom.value = false
  el.scrollTop += target.getBoundingClientRect().top - el.getBoundingClientRect().top - 16
  lastScrollTop = el.scrollTop
  onChatScroll()
  hiddenAnchorPreview.value = index
}
const projects = ref<Project[]>([])
const selectedProjectId = ref<string | null>(null)
const currentProject = computed(() => projects.value.find(p => p.id === (active.value ? active.value.projectId : selectedProjectId.value)) || null)
const knowledgeDefaultOpen = ref<boolean>(storage.read('agentforge.knowledgeDefaultOpen', true))
const wrapPreview = ref<boolean>(storage.read('agentforge.wrapPreview', false))
const previewFontSize = ref<number>(storage.read('agentforge.previewFontSize', 12))
watch(wrapPreview, value => storage.write('agentforge.wrapPreview', value))
watch(previewFontSize, value => storage.write('agentforge.previewFontSize', value))
const sendShortcut = ref<'enter' | 'ctrlEnter'>(storage.read('agentforge.sendShortcut', 'enter'))
watch(knowledgeDefaultOpen, value => storage.write('agentforge.knowledgeDefaultOpen', value))
watch(sendShortcut, value => storage.write('agentforge.sendShortcut', value))
const showKnowledge = ref(knowledgeDefaultOpen.value)
const knowledgeWidth = ref<number>(storage.read('agentforge.knowledgeWidth', 320))
let resizingKnowledge = false
function resizeKnowledge(event: PointerEvent) {
  if (!resizingKnowledge) return
  const max = Math.max(260, Math.min(640, window.innerWidth - (window.innerWidth > 900 && !sidebarCollapsed.value ? sidebarWidth.value : 0) - 280))
  knowledgeWidth.value = Math.max(260, Math.min(max, window.innerWidth - event.clientX))
}
function stopKnowledgeResize() {
  if (!resizingKnowledge) return
  resizingKnowledge = false
  document.body.classList.remove('resizing-knowledge')
  window.removeEventListener('pointermove', resizeKnowledge)
  window.removeEventListener('pointerup', stopKnowledgeResize)
  window.removeEventListener('pointercancel', stopKnowledgeResize)
  storage.write('agentforge.knowledgeWidth', knowledgeWidth.value)
}
function startKnowledgeResize(event: PointerEvent) {
  if (event.button !== 0) return
  event.preventDefault()
  resizingKnowledge = true
  document.body.classList.add('resizing-knowledge')
  window.addEventListener('pointermove', resizeKnowledge)
  window.addEventListener('pointerup', stopKnowledgeResize)
  window.addEventListener('pointercancel', stopKnowledgeResize)
}
function resizeKnowledgeKey(event: KeyboardEvent) {
  if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return
  event.preventDefault()
  const max = Math.max(260, Math.min(640, window.innerWidth - (window.innerWidth > 900 && !sidebarCollapsed.value ? sidebarWidth.value : 0) - 280))
  knowledgeWidth.value = Math.max(260, Math.min(max, knowledgeWidth.value + (event.key === 'ArrowLeft' ? 20 : -20)))
  storage.write('agentforge.knowledgeWidth', knowledgeWidth.value)
}
const sourceView = ref<Source | null>(null)
const defaultSearch = ref<SearchSettings>({ ...normalizeSearchSettings(storage.read<unknown>('agentforge.searchDefaults', {})), path: '' })
const draftSearch = ref<SearchSettings>({ ...defaultSearch.value })
const chatSearch = computed(() => {
  if (!active.value) return draftSearch.value
  const existing = active.value.searchSettings
  const normalized = normalizeSearchSettings(existing, { ...defaultSearch.value, path: '' })
  if (!existing || Object.keys(normalized).some(key => existing[key as keyof SearchSettings] !== normalized[key as keyof SearchSettings])) active.value.searchSettings = normalized
  return active.value.searchSettings!
})
const searchDefaultsDraft = ref<SearchSettings>({ ...defaultSearch.value })
const searchSaved = ref(false)
function saveSearchDefaults() {
  const n = Number(searchDefaultsDraft.value.topK)
  if (!Number.isInteger(n) || n < 1 || n > 20) return
  defaultSearch.value = { ...searchDefaultsDraft.value, path: '' }
  storage.write('agentforge.searchDefaults', defaultSearch.value)
  searchSaved.value = true
}
watch(searchDefaultsDraft, () => { searchSaved.value = false }, { deep: true })
const requestStatus = ref('')
const retrievalProgress = ref<ProgressStage[]>([])
const progressNow = ref(Date.now())
const elapsedSeconds = ref(0)
function formatElapsed(n: number) { n = Math.floor(n); return n >= 60 ? `${Math.floor(n / 60)}分${n % 60}秒` : `${n}秒` }
const stageNames: Record<string,string> = { preparing:'读取索引与筛选范围', sparse:'计算关键词相关性', loading_embedding:'准备向量模型', embedding_wait:'等待正在加载的向量模型', embedding_import:'导入模型依赖', embedding_device_check:'检查推理设备', embedding_load_model:'加载模型文件并准备设备', embedding_cached:'复用已加载模型', embedding:'将问题转换为向量', embedding_cuda:'将问题转换为向量', embedding_cpu:'将问题转换为向量', matching:'匹配已索引的内容片段', ranking:'整理候选结果', loading_reranker:'准备重排模型', reranking:'重排候选结果', reranking_cpu:'重排候选结果', reranking_cuda:'重排候选结果' }
let projectTimer: ReturnType<typeof setTimeout> | undefined
let projectRequest = 0
let projectsUnmounted = false
function scheduleProjectRefresh() {
  if (projectTimer) clearTimeout(projectTimer)
  projectTimer = undefined
  if (!projectsUnmounted && projects.value.some(project => project.status === 'indexing' || project.status === 'pending')) {
    projectTimer = setTimeout(() => { void refreshProjects() }, 2000)
  }
}
async function refreshProjects() {
  const request = ++projectRequest
  try {
    const response = await fetch('/api/projects')
    if (!response.ok) throw new Error('项目状态获取失败')
    const data = await response.json()
    if (!projectsUnmounted && request === projectRequest) projects.value = data
  } catch {
    // 保留上一次状态；构建期间网络暂时失败时会继续重试。
  } finally {
    if (request === projectRequest) scheduleProjectRefresh()
  }
}
async function importProjectFor(moveId?: string) {
  addMenuOpen.value = false
  try {
    const selection = await fetch('/api/projects/choose-directory', { method: 'POST' })
    if (!selection.ok) { const data = await selection.json(); throw new Error(data.detail || '无法打开目录选择器') }
    const { path } = await selection.json()
    if (!path) return
    if (!window.confirm(`确认你有权导入和索引此目录？\n${path}`)) return
    const response = await fetch('/api/projects', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ path, authorized: true }) })
    if (!response.ok) throw new Error('导入失败，请检查目录路径和权限')
    const project = await response.json()
    await refreshProjects()
    if (moveId) moveChatToProject(moveId, project.id)
    else { selectedProjectId.value = project.id; activeId.value = null; showKnowledge.value = knowledgeDefaultOpen.value }
  } catch (e) { error.value = e instanceof Error ? e.message : '导入失败' }
}
function importProject() { return importProjectFor() }
async function updateProject() {
  if (!currentProject.value) return
  try { const response = await fetch(`/api/projects/${currentProject.value.id}/index`, { method: 'POST' }); if (!response.ok) throw new Error('无法更新索引'); await refreshProjects() }
  catch (e) { error.value = e instanceof Error ? e.message : '更新失败' }
}
function selectProject(id: string) { if (loading.value) return; draftSearch.value = { ...defaultSearch.value, path: '', language: '' }; selectedProjectId.value = id; activeId.value = null; sourceView.value = null; showKnowledge.value = knowledgeDefaultOpen.value }
function openSource(source: Source) { sourceView.value = source; showKnowledge.value = true }
const searchOpen = ref(false)
const searchQuery = ref('')
const searchInput = ref<HTMLInputElement | null>(null)
const searchFilter = ref<'all' | 'projects' | 'chats'>('all')
const filteredProjects = computed(() => projects.value.filter(p => p.name.toLocaleLowerCase().includes(searchQuery.value.trim().toLocaleLowerCase())))
const filteredChats = computed(() => conversations.value.filter(c => c.title.toLocaleLowerCase().includes(searchQuery.value.trim().toLocaleLowerCase())))
function openSearch() { searchQuery.value = ''; searchFilter.value = 'all'; searchOpen.value = true; nextTick(() => searchInput.value?.focus()) }
const moveTarget = ref<string | null>(null)
const moveQuery = ref('')
function openMove(chat: Conversation) { moveTarget.value = chat.id; moveQuery.value = '' }
function removeChatFromProject(id: string) {
  const chat = conversations.value.find(c => c.id === id)
  if (!chat || loading.value || !chat.projectId) return
  chat.projectId = undefined
  chat.searchSettings = undefined
  if (activeId.value === id) { selectedProjectId.value = null; sourceView.value = null }
  moveTarget.value = null
}
function moveChatToProject(id: string, projectId: string) {
  const chat = conversations.value.find(c => c.id === id)
  if (!chat || loading.value) return
  if (chat.projectId !== projectId) {
    chat.projectId = projectId
    chat.searchSettings = { ...defaultSearch.value, path: '', language: '' }
    if (activeId.value === id) { selectedProjectId.value = projectId; sourceView.value = null; showKnowledge.value = knowledgeDefaultOpen.value }
  }
  collapsedProjects.value[projectId] = false
  moveTarget.value = null
}
const settingsOpen = ref(false)
watch(settingsOpen, open => { if (open) { searchDefaultsDraft.value = { ...defaultSearch.value }; searchSaved.value = false } })
const addMenuOpen = ref(false)
const deleteTarget = ref<string | null>(null)
const settingsTab = ref<'general' | 'model' | 'search'>('general')
const retrievalModelStatus = ref<{ embedding_directory_available: boolean; reranker_directory_available: boolean } | null>(null)
watch([settingsOpen, settingsTab], async ([open, tab]) => {
  if (!open || tab !== 'search') return
  try {
    const response = await fetch('/api/retrieval/models')
    retrievalModelStatus.value = response.ok ? await response.json() : null
  } catch { retrievalModelStatus.value = null }
})
const chatScroll = ref<HTMLElement | null>(null)
const followBottom = ref(true)
const showScrollButton = ref(false)
let lastScrollTop = 0

function scrollToBottom() {
  const el = chatScroll.value
  if (!el) return
  followBottom.value = true
  el.scrollTop = el.scrollHeight
  lastScrollTop = el.scrollTop
  showScrollButton.value = false
  onChatScroll()
}
function onChatScroll() {
  const el = chatScroll.value
  if (!el) return
  const distance = el.scrollHeight - el.clientHeight - el.scrollTop
  const anchors = userAnchors.value
  const viewport = el.getBoundingClientRect()
  const threshold = viewport.top + el.clientHeight * 0.5
  let current = anchors[0]?.index ?? 0
  for (const item of anchors) {
    const target = el.querySelector<HTMLElement>(`[data-message-index="${item.index}"]`)
    if (target && target.getBoundingClientRect().top <= threshold) current = item.index
    else if (target) break
  }
  // At the bottom the last exchange is active even when its question cannot reach the midpoint.
  if (distance <= 2 && anchors.length) current = anchors[anchors.length - 1].index
  activeAnchor.value = current
  if (el.scrollTop < lastScrollTop - 1) followBottom.value = false
  if (distance <= 24) followBottom.value = true
  showScrollButton.value = distance >= el.clientHeight && el.clientHeight > 0
  lastScrollTop = el.scrollTop
}
function onChatWheel(event: WheelEvent) {
  if (event.deltaY < 0) followBottom.value = false
}
let controller: AbortController | null = null

let conversationsReady = false
let saveTimer: ReturnType<typeof setTimeout> | undefined
let saveQueue = Promise.resolve()
const savedSnapshots = new Map<string, string>()
function queueConversationSave(chat: Conversation) {
  const body = JSON.stringify(chat)
  if (savedSnapshots.get(chat.id) === body) return
  savedSnapshots.set(chat.id, body)
  saveQueue = saveQueue.then(async () => {
    const response = await fetch(`/api/conversations/${encodeURIComponent(chat.id)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body })
    if (!response.ok) throw new Error('保存会话失败')
  }).catch(() => { savedSnapshots.delete(chat.id); error.value = '会话保存到服务器失败，浏览器本地副本仍保留。' })
}
watch(conversations, value => {
  storage.write('agentforge.chats', value)
  if (!conversationsReady) return
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => value.forEach(queueConversationSave), 600)
}, { deep: true })
async function loadConversations() {
  try {
    const local = storage.read<Conversation[]>('agentforge.chats', [])
    const response = await fetch('/api/conversations/import', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(local) })
    if (!response.ok) throw new Error('迁移失败')
    const data = await response.json()
    if (!Array.isArray(data.conversations)) throw new Error('会话数据格式错误')
    // Retain local changes made while the migration request was in flight.
    const localNow = conversations.value
    const server = data.conversations as Conversation[]
    const result = [...server]
    for (const chat of localNow) if (!result.some(item => item.id === chat.id)) result.push(chat)
    for (const chat of server) savedSnapshots.set(chat.id, JSON.stringify(chat))
    conversations.value = result
    if (!activeId.value && result.length) activeId.value = result[0].id
    conversationsReady = true
    result.forEach(queueConversationSave)
  } catch {
    error.value = '无法连接会话数据库，当前继续使用浏览器本地记录。'
  }
}
watch(theme, value => storage.write('agentforge.theme', value))
watch(temperature, value => storage.write('agentforge.temperature', value))
watch(maxTokens, value => storage.write('agentforge.maxTokens', value))
watch(maxAgentSteps, value => storage.write('agentforge.maxAgentSteps', value))
watch(maxToolCalls, value => storage.write('agentforge.maxToolCalls', value))
watch(() => retrievalProgress.value.length, () => { if (followBottom.value) nextTick(() => { if (followBottom.value) scrollToBottom() }) })
watch(() => active.value?.messages.map(m => m.content).join(''), () => nextTick(() => {
  if (followBottom.value) scrollToBottom()
  else onChatScroll()
}))
watch(activeId, () => {
  editingIndex.value = null
  activeAnchor.value = 0
  followBottom.value = true
  lastScrollTop = 0
  showScrollButton.value = false
  nextTick(scrollToBottom)
})
const dark = ref(false)
const media = window.matchMedia('(prefers-color-scheme: dark)')
function applyTheme() { dark.value = theme.value === 'dark' || (theme.value === 'system' && media.matches) }
watch(theme, applyTheme, { immediate: true })
function closeModelMenu(event: PointerEvent) {
  if (!modelPicker.value?.contains(event.target as Node)) modelMenuOpen.value = false
  if (searchSettings.value && !searchSettings.value.contains(event.target as Node)) searchSettings.value.open = false
}
function onModelMenuKey(event: KeyboardEvent) {
  if (event.key === 'Escape' && modelMenuOpen.value) {
    modelMenuOpen.value = false
    modelTrigger.value?.focus()
  }
}
function moveModelFocus(event: KeyboardEvent) {
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
  event.preventDefault()
  const items = Array.from(modelPicker.value?.querySelectorAll<HTMLButtonElement>('.model-option') ?? [])
  if (!items.length) return
  const current = items.indexOf(document.activeElement as HTMLButtonElement)
  const next = current === -1 ? (event.key === 'ArrowDown' ? 0 : items.length - 1)
    : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
  items[next].focus()
}
function chooseModel(value: string) {
  model.value = value
  modelMenuOpen.value = false
  modelTrigger.value?.focus()
}
onUnmounted(() => {
  document.removeEventListener('pointerdown', closeModelMenu)
  document.removeEventListener('keydown', onModelMenuKey)
  media.removeEventListener('change', applyTheme)
  projectsUnmounted = true
  projectRequest++
  if (projectTimer) clearTimeout(projectTimer)
  stopKnowledgeResize()
  stopSidebarResize()
})
onMounted(async () => {
  await nextTick()
  scrollToBottom()
  await Promise.all([refreshProjects(), loadConversations()])
  document.addEventListener('pointerdown', closeModelMenu)
  document.addEventListener('keydown', onModelMenuKey)
  media.addEventListener('change', applyTheme)
  try {
    const response = await fetch('/api/models')
    if (!response.ok) throw new Error()
    const data = await response.json()
    models.value = data.models
    modelNames.value = data.names || {}
    model.value = data.default || models.value[0] || ''
  } catch { error.value = '无法加载模型列表，请检查后端服务。' }
})
function newChat() { if (loading.value) return; draftSearch.value = { ...defaultSearch.value }; selectedProjectId.value = null; sourceView.value = null; activeId.value = null; input.value = ''; error.value = ''; sidebarOpen.value = false }
function clearProject() {
  if (loading.value || active.value) return
  selectedProjectId.value = null
  sourceView.value = null
}
function chooseDraftProject(id: string) {
  if (loading.value || active.value) return
  if (selectedProjectId.value !== id) draftSearch.value = { ...draftSearch.value, path: '', language: '' }
  selectedProjectId.value = id
  sourceView.value = null
  showKnowledge.value = knowledgeDefaultOpen.value
  addMenuOpen.value = false
}
function selectChat(id: string) { if (loading.value) return; activeId.value = id; selectedProjectId.value = conversations.value.find(c => c.id === id)?.projectId || null; sourceView.value = null; error.value = ''; sidebarOpen.value = false }
const renameTarget = ref<string | null>(null)
const renameValue = ref('')
const renameInput = ref<HTMLInputElement | null>(null)
function renameChat(chat: Conversation) {
  renameTarget.value = chat.id
  renameValue.value = chat.title
  nextTick(() => { renameInput.value?.focus(); renameInput.value?.select() })
}
function saveRename() {
  const chat = conversations.value.find(item => item.id === renameTarget.value)
  const title = renameValue.value.trim()
  if (!chat || !title) return
  chat.title = title
  renameTarget.value = null
}
function deleteChat(id: string) {
  if (loading.value) return
  if (saveTimer) clearTimeout(saveTimer)
  if (conversationsReady) {
    saveQueue = saveQueue.then(async () => {
      const response = await fetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })
      if (!response.ok) throw new Error('删除失败')
      savedSnapshots.delete(id)
    }).catch(() => { error.value = '服务器会话删除失败，请重试。' })
  }
  conversations.value = conversations.value.filter(c => c.id !== id)
  if (activeId.value === id) { activeId.value = null; selectedProjectId.value = null }
  deleteTarget.value = null
}
function reloadReply(index: number) {
  const chat = active.value
  if (!chat || loading.value || index !== chat.messages.length - 1 || chat.messages[index]?.role !== 'assistant') return
  const questionIndex = index - 1
  if (chat.messages[questionIndex]?.role !== 'user') return
  void send({ index: questionIndex, value: chat.messages[questionIndex].content, regenerate: true })
}
function onKeydown(event: KeyboardEvent) { if (event.key === 'Enter' && !event.isComposing && (sendShortcut.value === 'enter' ? !event.shiftKey && !event.ctrlKey && !event.metaKey : (event.ctrlKey || event.metaKey))) { event.preventDefault(); send() } }
async function send(edit?: { index: number; value: string; regenerate?: boolean }) {
  const content = (edit ? edit.value : input.value).trim()
  if (!content || loading.value) return
  if (!active.value) {
    const chat: Conversation = { id: crypto.randomUUID(), title: content.slice(0, 28), messages: [], updated: Date.now(), projectId: selectedProjectId.value || undefined, searchSettings: { ...draftSearch.value } }
    conversations.value.unshift(chat); activeId.value = chat.id
  }
  const chat = active.value!
  if (edit && (edit.index !== lastUserIndex.value || chat.messages[edit.index]?.role !== 'user')) return
  const previousMessages = edit ? chat.messages.map(message => ({ ...message })) : null
  const previousUpdated = chat.updated
  followBottom.value = true
  if (edit) chat.messages.splice(edit.index, chat.messages.length - edit.index, { ...chat.messages[edit.index], content, createdAt: edit.regenerate ? chat.messages[edit.index].createdAt : Date.now() })
  else chat.messages.push({ role: 'user', content, createdAt: Date.now() })
  chat.updated = Date.now()
  if (!edit) input.value = ''
  loading.value = true; error.value = ''; controller = new AbortController()
  const started = Date.now(); elapsedSeconds.value = 0; retrievalProgress.value = []; progressNow.value = started
  const elapsedTimer = setInterval(() => { progressNow.value = Date.now(); elapsedSeconds.value = Math.floor((progressNow.value-started)/1000) }, 1000)
  let assistant: Message | undefined
  try {
    if (chat.projectId) {
      requestStatus.value = '正在处理项目问题'
      const history = recentAgentHistory(chat.messages.slice(0, -1))
      const retrieval = { mode: chatSearch.value.mode, top_k: chatSearch.value.topK, rerank: chatSearch.value.rerank, path: chatSearch.value.path.trim(), language: chatSearch.value.language, allow_fallback: chatSearch.value.allowFallback ?? true }
      assistant = { role: 'assistant', content: '', agentEvents: [], agentStatus: 'running', createdAt: Date.now() }
      chat.messages.push(assistant)
      assistant = chat.messages[chat.messages.length - 1]
      const pending = assistant
      const result = await runReadOnlyAgent({
        project_id: chat.projectId, task: content, model: model.value || null, retrieval, history,
        options: { temperature: temperature.value, max_tokens: Math.min(8192, Math.max(1, maxTokens.value)), max_steps: Math.min(20, Math.max(1, maxAgentSteps.value)), max_tool_calls: Math.min(40, Math.max(1, maxToolCalls.value)) },
      }, controller.signal, (events, status) => { pending.agentEvents = events; pending.agentStatus = status })
      pending.runId = result.id; pending.agentEvents = result.events || []; pending.agentStatus = result.status
      pending.sources = result.sources || []
      pending.content = result.answer || result.reason || `任务状态：${result.status}`
      return
    }
    let outgoingMessages: Array<{ role: string; content: string }> = [...chat.messages]
    let sources: Source[] = []
    requestStatus.value = '正在生成回答'
    const response = await fetch('/api/chat/stream', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
      body: JSON.stringify({ messages: outgoingMessages, model: model.value || null, temperature: temperature.value, max_tokens: maxTokens.value }),
    })
    if (!response.ok || !response.body) throw new Error('请求失败，请检查后端服务。')
    const reader = response.body.getReader(); const decoder = new TextDecoder()
    let buffer = ''; let completed = false
    try {
      while (true) {
        const { value, done } = await reader.read()
        buffer += decoder.decode(value, { stream: !done })
        let boundary = buffer.indexOf('\n\n')
        while (boundary !== -1) {
          const event = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2)
          const data = event.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n')
          if (data) {
            const payload = JSON.parse(data)
            if (payload.type === 'error') throw new Error(payload.message || '模型调用失败')
            if (payload.type === 'done') completed = true
            if (payload.type === 'delta') {
              if (!assistant) { chat.messages.push({ role: 'assistant', content: '', sources, retrievalProgress: retrievalProgress.value.map(stage => ({ ...stage })), createdAt: Date.now() }); assistant = chat.messages[chat.messages.length - 1] }
              assistant.content += payload.content
            }
          }
          boundary = buffer.indexOf('\n\n')
        }
        if (done) break
      }
      if (!completed) throw new Error('回答传输中断，请重试。')
      if (assistant && sources.length) {
        const citations = [...assistant.content.matchAll(/\[(\d+)\]/g)].map(m => Number(m[1]))
        if (!citations.length || citations.some(n => n < 1 || n > sources.length)) assistant.content += '\n\n⚠️ 回答的来源编号缺失或超出检索结果范围，请核对下方来源。'
      }
    } finally { await reader.cancel(); reader.releaseLock() }
  } catch (e) {
    const stopped = e instanceof DOMException && e.name === 'AbortError'
    error.value = stopped ? '已停止生成。' : e instanceof Error ? e.message : '请求失败'
    if (stopped && assistant && chat.projectId) { assistant.content ||= '任务已取消。'; assistant.interrupted = true; assistant.agentStatus = 'cancelled' }
    else if (assistant && assistant.content) { assistant.interrupted = true }
    else if (previousMessages) { chat.messages = previousMessages; chat.updated = previousUpdated; assistant = undefined }
    else { if (assistant) chat.messages.pop(); chat.messages.pop(); assistant = undefined; input.value = content }
  } finally { clearInterval(elapsedTimer); if (assistant) assistant.elapsedSeconds = Math.floor((Date.now()-started)/1000); controller = null; loading.value = false; requestStatus.value = '' }
}
</script>

<template>
  <div class="app" :class="{ dark, 'sidebar-collapsed': sidebarCollapsed }" :style="{ '--knowledge-width': knowledgeWidth + 'px', '--sidebar-width': sidebarWidth + 'px' }">
    <header class="topbar"><div class="main-header-left"><button class="sidebar-toggle" type="button" :aria-label="(sidebarCollapsed && !sidebarOpen) ? '展开侧边栏' : '收起侧边栏'" @click="toggleSidebar"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg></button><div class="project-heading"><template v-if="currentProject"><span class="project-heading-name" :title="currentProject.name">{{ currentProject.name }}</span><span v-if="active" class="heading-divider">/</span></template><span v-if="active" class="conversation-heading-name" :title="active.title">{{ active.title }}</span></div></div><div class="heading-actions"><ConversationMenu v-if="active" :pinned="active.pinned" :disabled="loading" @rename="renameChat(active)" @pin="active.pinned = !active.pinned" @delete="deleteTarget = active.id" @move="openMove(active)" /><button v-if="currentProject" class="knowledge-toggle" type="button" :aria-expanded="showKnowledge" @click="showKnowledge = !showKnowledge"><span aria-hidden="true">▤</span>{{ showKnowledge ? '收起知识库' : '展开知识库' }}</button></div></header>
    <div v-if="sidebarOpen" class="mobile-scrim" @click="sidebarOpen = false"></div>
    <aside class="sidebar" :class="{ open: sidebarOpen }"><div class="sidebar-brand"><span class="sidebar-logo"><img :src="agentforgeMark" alt="" aria-hidden="true"><span>AgentForge</span></span><button class="sidebar-search-button" type="button" aria-label="搜索" title="搜索" @click="openSearch"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/></svg></button></div>

      <button class="new-chat" :disabled="loading" @click="newChat"><svg class="new-chat-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M12 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-6"/><path d="m10 14 1-4 7-7a2.1 2.1 0 0 1 3 3l-7 7-4 1Z"/></svg><span>新建对话</span></button>
      <div class="nav-scroll">
        <details open class="nav-group pinned-group"><summary><span>置顶会话</span><svg class="nav-chevron" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg></summary><ChatRow v-for="chat in conversations.filter(c => c.pinned)" :key="chat.id" :chat="chat" :selected="activeId === chat.id" :loading="loading" @select="selectChat(chat.id)" @pin="chat.pinned = !chat.pinned" @rename="renameChat(chat)" @delete="deleteTarget = chat.id" @move="openMove(chat)" /></details>
        <details open class="nav-group project-group"><summary><span>项目工作区</span><svg class="nav-chevron" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg><button type="button" aria-label="添加本地项目" data-tip="添加本地项目" @click.stop.prevent="importProject">＋</button></summary><div v-for="project in projects" :key="project.id" class="project-entry"><button type="button" class="project-name" :aria-expanded="!collapsedProjects[project.id]" @click="toggleProject(project.id)"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path v-if="collapsedProjects[project.id]" d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/><template v-else><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v1H5l-2 8V7Z"/><path d="m5 10-2 8a1 1 0 0 0 1 1h13a2 2 0 0 0 2-1l3-6a1.3 1.3 0 0 0-1-2Z"/></template></svg><span>{{ project.name }}</span></button><div v-show="!collapsedProjects[project.id]" class="project-conversations"><ChatRow v-for="chat in conversations.filter(c => c.projectId === project.id)" :key="chat.id" :chat="chat" :selected="activeId === chat.id" :loading="loading" @select="selectChat(chat.id)" @pin="chat.pinned = !chat.pinned" @rename="renameChat(chat)" @delete="deleteTarget = chat.id" @move="openMove(chat)" /></div></div></details>
        <details open class="nav-group recent-group"><summary><span>最近的对话</span><svg class="nav-chevron" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg></summary><div v-if="!conversations.length" class="history-empty">你的对话会显示在这里</div><ChatRow v-for="chat in conversations" :key="chat.id" :project-name="projects.find(p => p.id === chat.projectId)?.name" :chat="chat" :selected="activeId === chat.id" :loading="loading" @select="selectChat(chat.id)" @pin="chat.pinned = !chat.pinned" @rename="renameChat(chat)" @delete="deleteTarget = chat.id" @move="openMove(chat)" /></details>
      </div>
      <div class="sidebar-bottom"><button class="profile" @click="settingsOpen = true"><span class="avatar">A</span><span class="profile-text"><b>我的工作空间</b><small>设置与偏好</small></span><span class="dots">···</span></button></div>
    </aside>
    <div v-if="!sidebarCollapsed" class="sidebar-resizer" role="separator" tabindex="0" aria-label="调整左侧栏宽度" aria-orientation="vertical" :aria-valuenow="sidebarWidth" aria-valuemin="200" aria-valuemax="440" @pointerdown="startSidebarResize" @keydown="resizeSidebarKey"></div>
    <main class="main">


      <div ref="chatScroll" class="chat-scroll" @scroll="onChatScroll" @wheel.passive="onChatWheel">
        <div v-if="!active?.messages.length" class="welcome"><div class="welcome-symbol"><img :src="agentforgeMark" alt="AgentForge 标志"></div><div class="eyebrow">YOUR AI WORKSPACE</div><h1>有什么可以帮你？</h1><p>从一个问题开始，一起探索、思考和创造。</p><div class="suggestions"><button @click="input = '帮我解释一个技术概念'">✧ <span>解释一个概念<small>把复杂问题讲清楚</small></span> ↗</button><button @click="input = '帮我分析并解决一个问题'">⌘ <span>解决一个问题<small>一起梳理思路</small></span> ↗</button><button @click="input = '帮我审查一段代码'">⌁ <span>审查一段代码<small>发现可以改进的地方</small></span> ↗</button></div></div>
        <div v-else class="messages"><article v-for="(message, index) in active.messages" :key="index" :data-message-index="index" class="message" :class="message.role"><div class="message-body"><div v-if="message.role === 'assistant' && (message.elapsedSeconds != null || (loading && index === active.messages.length - 1))" class="response-time">运行耗时 {{ formatElapsed(message.elapsedSeconds ?? elapsedSeconds) }}</div><details v-if="message.role === 'assistant' && message.retrievalProgress?.length" class="retrieval-details"><summary><span class="retrieval-title">检索过程</span><span class="retrieval-count">{{ message.retrievalProgress.length }} 个阶段</span><svg class="retrieval-chevron" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg></summary><ProgressLog :stages="message.retrievalProgress" :now="progressNow" /></details><AgentTimeline v-if="message.agentEvents?.length || message.agentStatus" :events="message.agentEvents || []" :status="message.agentStatus || ''" /><div v-if="message.interrupted" class="message-interrupted">回答已中断，已保留生成内容</div><div v-if="message.role === 'assistant'" class="message-name"><img class="message-brand-mark" :src="agentforgeMark" alt="" aria-hidden="true">AgentForge <span>{{ modelName(model) }}</span></div><div v-if="message.role === 'assistant'" class="message-content markdown" v-memo="[message.content, message.sources]" v-html="renderMarkdown(message.content, message.agentStatus ? [] : message.sources)" @click="handleCitation($event, message.agentStatus ? [] : message.sources)"></div><form v-else-if="editingIndex === index" class="message-edit" @submit.prevent="submitEdit"><textarea v-model="editText" aria-label="修改消息" rows="4"></textarea><div class="message-edit-actions"><button type="button" @click="editingIndex = null">取消</button><button type="submit" :disabled="!editText.trim() || loading">发送</button></div></form><UserMessage v-else :content="message.content" /><details v-if="message.sources?.length" class="sources"><summary>查看参考资料（{{ message.sources.length }}）</summary><button v-for="(source, sourceIndex) in message.sources" :key="sourceIndex" @click="openSource(source)">[{{ sourceIndex + 1 }}] {{ source.path }} · {{ source.start_line }}–{{ source.end_line }} 行</button></details><div class="message-tools"><time v-if="message.createdAt" :datetime="new Date(message.createdAt).toISOString()">{{ messageTime(message.createdAt) }}</time><MessageAction :label="copiedMessage === active.id + ':' + index ? '已复制' : '复制消息'" @click="copyMessage(message.content, active.id + ':' + index)"><svg v-if="copiedMessage === active.id + ':' + index" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg><svg v-else viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="11" height="11" rx="2"/><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2"/></svg></MessageAction><MessageAction v-if="message.role === 'assistant' && index === active.messages.length - 1 && index > 0 && active.messages[index - 1].role === 'user'" label="重新加载回复" :disabled="loading" @click="reloadReply(index)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5M5 9a7 7 0 0 1 12-2l3 3M19 15a7 7 0 0 1-12 2l-3-3"/></svg></MessageAction><button v-if="message.role === 'user' && index === lastUserIndex && editingIndex !== index" type="button" :disabled="loading" aria-label="修改消息" title="修改消息" @click="startEdit(index)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l4-.8L19 8.2 15.8 5 4.8 16zM14.5 6.3l3.2 3.2"/></svg></button></div></div></article><div v-if="loading && active.messages[active.messages.length - 1]?.role === 'user'" class="thinking"><div class="waiting-status"><span class="waiting-spinner"></span><span>{{ requestStatus || '正在思考' }} · 已用 {{ formatElapsed(elapsedSeconds) }}</span></div><ProgressLog v-if="retrievalProgress.length" :stages="retrievalProgress" :now="progressNow" :running="!retrievalProgress[retrievalProgress.length - 1].finishedAt" /></div></div>
      </div>
      <nav v-if="userAnchors.length" class="anchor-rail" :style="{ '--anchor-count': userAnchors.length }" aria-label="对话锚点">
        <div v-for="item in userAnchors" :key="item.index" class="anchor-entry" :class="{ 'preview-hidden': hiddenAnchorPreview === item.index }" @mouseenter="hiddenAnchorPreview = null" @focusin="hiddenAnchorPreview = null">
          <button type="button" class="anchor-tick" :class="{ current: activeAnchor === item.index }" :aria-label="`跳转到：${item.message.content.slice(0, 50)}`" :aria-current="activeAnchor === item.index ? 'location' : undefined" @click="jumpToMessage(item.index)"><span></span></button>
          <div class="anchor-preview" aria-hidden="true">
            <div class="anchor-preview-title">{{ item.message.content }}</div>
            <div v-if="item.reply" class="anchor-preview-reply">{{ item.reply }}</div>
            <div v-else class="anchor-preview-reply">暂无回复</div>
          </div>
        </div>
      </nav>
      <div class="composer-area"><button v-if="showScrollButton" type="button" class="scroll-bottom" aria-label="滚动到底部" @click="scrollToBottom">↓</button><div v-if="error" class="error-message" role="alert">{{ error }} <button aria-label="关闭提示" @click="error = ''">×</button></div><form class="composer" @submit.prevent="send()"><div v-if="currentProject" class="composer-context"><span class="composer-context-project" :title="currentProject.name">{{ currentProject.name }}</span><button v-if="!active" type="button" :disabled="loading" aria-label="取消当前项目" title="取消当前项目" @click="clearProject">×</button></div><div v-if="currentProject && (chatSearch.path || chatSearch.language)" class="scope-label">检索范围：{{ chatSearch.path || '整个项目' }} {{ chatSearch.language }} <button type="button" @click="chatSearch.path = ''; chatSearch.language = ''">×</button></div><textarea v-model="input" rows="1" placeholder="向 AgentForge 发送消息…" aria-label="消息" @keydown="onKeydown"></textarea><div class="composer-bottom"><div class="composer-hint"><div class="add-menu-wrap"><button type="button" class="add-trigger" aria-label="添加" :aria-expanded="addMenuOpen" @click="addMenuOpen = !addMenuOpen">＋</button><div v-if="addMenuOpen" class="add-menu"><template v-if="!active"><div class="add-menu-heading">选择已有项目</div><div v-if="projects.length" class="add-project-list"><button v-for="project in projects" :key="project.id" type="button" :disabled="loading" @click="chooseDraftProject(project.id)"><span class="add-project-name">{{ project.name }}</span><span v-if="selectedProjectId === project.id" aria-label="当前选中">✓</span></button></div><div v-else class="add-menu-empty">暂无已导入的项目</div></template><button type="button" @click="importProject">添加本地项目</button></div></div><details v-if="currentProject" ref="searchSettings" class="search-settings"><summary title="检索范围与高级设置"><span>检索设置</span></summary><div class="search-popover"><div class="search-popover-title">检索设置 <small>仅当前会话</small></div><div class="search-controls"><label class="search-field path-field"><span>项目内路径</span><input v-model="chatSearch.path" placeholder="留空搜索整个项目，例如 backend/"><small>填写相对于项目根目录的文件或文件夹路径</small></label><label class="search-field"><span>文件类型</span><select v-model="chatSearch.language"><option value="">所有类型</option><option value="python">Python</option><option value="javascript">JavaScript</option><option value="typescript">TypeScript</option><option value="vue">Vue</option><option value="java">Java</option><option value="c">C</option><option value="cpp">C++</option><option value="markdown">Markdown</option><option value="api">API</option></select></label><label class="search-field"><span>检索方式</span><select v-model="chatSearch.mode"><option value="auto">Auto（自动选择）</option><option value="hybrid">混合检索</option><option value="bm25">BM25稀疏检索</option><option value="vector">稠密向量检索</option></select></label><label class="search-field"><span>结果数量</span><input v-model.number="chatSearch.topK" type="number" min="1" max="20"></label><label class="rerank-field"><input v-model="chatSearch.rerank" type="checkbox"> 启用重排</label><label class="rerank-field"><input v-model="chatSearch.allowFallback" type="checkbox"> 允许自动降级</label><button type="button" @click="Object.assign(chatSearch, { ...defaultSearch, path: '' })">恢复全局默认</button></div></div></details></div><div class="composer-actions"><div ref="modelPicker" class="model-picker">
          <button ref="modelTrigger" class="model-trigger" type="button" aria-label="选择模型" aria-haspopup="menu" :aria-expanded="modelMenuOpen" :disabled="loading || !models.length" @click="modelMenuOpen = !modelMenuOpen">
            <span class="status-dot"></span>
            <span class="model-trigger-name">{{ model ? modelName(model) : '模型未连接' }}</span>
            <svg class="chevron" :class="{ rotated: modelMenuOpen }" viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4" /></svg>
          </button>
          <div v-if="modelMenuOpen" class="model-menu" role="menu" aria-label="可用模型" @keydown="moveModelFocus">
            <div class="model-menu-heading">可用模型</div>
            <button v-for="m in models" :key="m" type="button" role="menuitemradio" :aria-checked="model === m" class="model-option" @click="chooseModel(m)">
              <span class="model-option-icon">✳</span>
              <span class="model-option-text"><strong>{{ modelName(m) }}</strong><small>{{ model === m ? '当前使用' : '点击切换' }}</small></span>
              <span v-if="model === m" class="model-check" aria-hidden="true">✓</span>
            </button>
          </div>
        </div><button v-if="loading" type="button" class="send-button stop" aria-label="停止生成" @click="controller?.abort()"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor"/></svg></button><button v-else class="send-button" :disabled="!input.trim()" aria-label="发送消息"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button></div></div></form><p class="disclaimer">AI 生成的内容可能有误，请核实重要信息。</p></div>
    </main>
    <div v-if="currentProject && showKnowledge" class="knowledge-resizer" role="separator" tabindex="0" aria-label="调整知识库宽度" aria-orientation="vertical" :aria-valuenow="knowledgeWidth" aria-valuemin="260" aria-valuemax="640" @pointerdown="startKnowledgeResize" @keydown="resizeKnowledgeKey"></div>
    <KnowledgePanel v-if="currentProject && showKnowledge" :project="currentProject" :source="sourceView" :wrap-preview="wrapPreview" :preview-font-size="previewFontSize" @close="showKnowledge = false" @refresh="refreshProjects" @update="updateProject" />
    <div v-if="searchOpen" class="search-overlay" @click.self="searchOpen = false" @keydown.esc="searchOpen = false"><section class="search-dialog" role="dialog" aria-modal="true" aria-label="搜索项目和会话"><div class="search-dialog-input"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/></svg><input ref="searchInput" v-model="searchQuery" placeholder="搜索项目和会话…" aria-label="搜索项目和会话"><button type="button" aria-label="关闭搜索" @click="searchOpen = false">×</button></div><div class="search-results"><div class="search-section-title">快捷操作</div><button type="button" class="search-result" :disabled="loading" @click="newChat(); searchOpen = false"><span class="search-result-icon">✎</span><span class="search-result-name">新建会话</span></button><button type="button" class="search-result" :disabled="loading" @click="searchOpen = false; importProject()"><span class="search-result-icon">▱</span><span class="search-result-name">添加本地项目</span></button><template v-if="searchFilter !== 'chats'"><div class="search-section-title">项目</div><button v-for="project in filteredProjects" :key="project.id" type="button" class="search-result" :disabled="loading" @click="selectProject(project.id); searchOpen = false"><span class="search-result-icon">▱</span><span class="search-result-name">{{ project.name }}</span></button><p v-if="!filteredProjects.length" class="search-empty">没有匹配的项目</p></template><template v-if="searchFilter !== 'projects'"><div class="search-section-title">会话</div><button v-for="chat in filteredChats" :key="chat.id" type="button" class="search-result" :disabled="loading" @click="selectChat(chat.id); searchOpen = false"><span class="search-result-icon">◯</span><span class="search-result-name">{{ chat.title }}</span><span class="search-result-meta">{{ projects.find(p => p.id === chat.projectId)?.name || '普通会话' }}</span></button><p v-if="!filteredChats.length" class="search-empty">没有匹配的会话</p></template></div><div class="search-tabs"><button v-for="tab in ([{id:'all',label:'全部'},{id:'projects',label:'项目'},{id:'chats',label:'会话'}] as const)" :key="tab.id" type="button" :class="{chosen: searchFilter === tab.id}" @click="searchFilter = tab.id">{{ tab.label }}</button></div></section></div>
    <div v-if="moveTarget" class="search-overlay" @click.self="moveTarget = null" @keydown.esc="moveTarget = null"><section class="search-dialog move-search-dialog" role="dialog" aria-modal="true" aria-labelledby="move-title"><div class="search-dialog-input"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m15.5 15.5 4.5 4.5"/></svg><input v-model="moveQuery" aria-label="搜索项目" placeholder="搜索项目…"><button type="button" aria-label="关闭" @click="moveTarget = null">×</button></div><div class="search-results"><div id="move-title" class="search-section-title">移至项目</div><button type="button" class="search-result" @click="importProjectFor(moveTarget!)"><span class="search-result-icon">＋</span><span class="search-result-name">添加本地项目</span></button><button v-if="conversations.find(c => c.id === moveTarget)?.projectId" type="button" class="search-result" @click="removeChatFromProject(moveTarget!)"><span class="search-result-icon">−</span><span class="search-result-name">移出项目，转为普通会话</span></button><div class="search-section-title">项目</div><button v-for="project in projects.filter(p => p.name.toLocaleLowerCase().includes(moveQuery.trim().toLocaleLowerCase()))" :key="project.id" type="button" class="search-result" @click="moveChatToProject(moveTarget!, project.id)"><span class="search-result-icon">▱</span><span class="search-result-name">{{ project.name }}</span><span v-if="conversations.find(c => c.id === moveTarget)?.projectId === project.id" class="search-result-meta">当前项目</span></button><p v-if="!projects.some(p => p.name.toLocaleLowerCase().includes(moveQuery.trim().toLocaleLowerCase()))" class="search-empty">没有匹配的项目</p></div></section></div>
    <div v-if="renameTarget" class="search-overlay" @click.self="renameTarget = null" @keydown.esc="renameTarget = null"><section class="search-dialog rename-search-dialog" role="dialog" aria-modal="true" aria-labelledby="rename-title"><form @submit.prevent="saveRename"><div class="search-dialog-input"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l4-.8L19 8.2 15.8 5 4.8 16zM14.5 6.3l3.2 3.2"/></svg><input ref="renameInput" v-model="renameValue" aria-label="聊天名称" maxlength="200" placeholder="输入聊天名称"><button type="button" aria-label="关闭" @click="renameTarget = null">×</button></div><div class="search-results rename-search-content"><div id="rename-title" class="search-section-title">重命名聊天</div><p class="rename-search-hint">保持简短且易于识别</p></div><div class="search-tabs rename-search-actions"><button type="button" @click="renameTarget = null">取消</button><button type="submit" class="chosen" :disabled="!renameValue.trim()">保存</button></div></form></section></div>
    <div v-if="deleteTarget" class="modal-backdrop" @click.self="deleteTarget = null" @keydown.esc="deleteTarget = null"><section class="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title"><h2 id="delete-title">删除会话？</h2><p>删除后无法恢复这条会话。</p><div><button type="button" @click="deleteTarget = null">取消</button><button type="button" class="confirm-delete" @click="deleteChat(deleteTarget!)">删除</button></div></section></div>
    <div v-if="settingsOpen" class="modal-backdrop" @click.self="settingsOpen = false"><section class="settings-modal" role="dialog" aria-modal="true" aria-labelledby="settings-title" @keydown.esc="settingsOpen = false"><div class="modal-head"><h2 id="settings-title">设置</h2><button class="icon-btn" aria-label="关闭设置" @click="settingsOpen = false">×</button></div><div class="settings-layout"><nav class="settings-nav"><button :class="{ chosen: settingsTab === 'general' }" @click="settingsTab = 'general'">◐ <span>通用</span></button><button :class="{ chosen: settingsTab === 'model' }" @click="settingsTab = 'model'">✧ <span>模型</span></button><button :class="{ chosen: settingsTab === 'search' }" @click="settingsTab = 'search'">⌕ <span>检索</span></button></nav><div class="settings-content"><template v-if="settingsTab === 'general'"><h3>通用</h3><p class="section-desc">自定义你的工作空间体验。</p><div class="setting-row"><div><strong>外观</strong><p>选择适合你的界面主题</p></div><select v-model="theme" aria-label="外观"><option value="system">跟随系统</option><option value="light">浅色</option><option value="dark">深色</option></select></div><div class="setting-row"><div><strong>发送消息</strong><p>选择键盘发送快捷键</p></div><select v-model="sendShortcut" aria-label="发送消息快捷键"><option value="enter">Enter 发送</option><option value="ctrlEnter">Ctrl / ⌘ + Enter 发送</option></select></div><div class="setting-row"><div><strong>项目知识库</strong><p>进入项目时默认展开知识库；当前页面仍可手动切换</p></div><input v-model="knowledgeDefaultOpen" type="checkbox" aria-label="进入项目时默认展开知识库"></div><div class="setting-row"><div><strong>文件预览自动换行</strong><p>在知识库预览中换行显示长文本</p></div><input v-model="wrapPreview" type="checkbox" aria-label="文件预览自动换行"></div><div class="setting-row"><div><strong>文件预览字号</strong><p>调整知识库中引用与文件内容的文字大小</p></div><select v-model.number="previewFontSize" aria-label="文件预览字号"><option :value="11">小</option><option :value="12">标准</option><option :value="14">大</option><option :value="16">特大</option></select></div><div class="setting-row"><div><strong>对话记录</strong><p>对话保存在后端数据库，并在浏览器保留副本</p></div><span class="setting-note">SQLite</span></div></template><template v-else-if="settingsTab === 'model'"><h3>模型设置</h3><p class="section-desc">模型切换立即生效，生成参数用于后续请求并保存在当前浏览器。</p><div class="setting-row"><div><strong>当前模型</strong><p>选择本次使用的模型，由后端提供可用列表</p></div><select v-model="model" aria-label="当前模型" :disabled="loading || !models.length"><option v-if="!models.length" value="">未连接</option><option v-for="item in models" :key="item" :value="item">{{ modelName(item) }}</option></select></div><div class="setting-row"><div><strong>Temperature</strong><p>较低的值使回答更稳定</p></div><input v-model.number="temperature" aria-label="Temperature" type="number" min="0" max="2" step="0.1"></div><div class="setting-row"><div><strong>最大输出 Token</strong><p>限制单次回答的长度</p></div><input v-model.number="maxTokens" aria-label="最大输出 Token" type="number" min="1" step="1"></div><div class="setting-row"><div><strong>Agent 最大模型轮数</strong><p>项目会话每次任务最多调用模型的轮数（1–20）。</p></div><input v-model.number="maxAgentSteps" aria-label="Agent 最大模型轮数" type="number" min="1" max="20" step="1"></div><div class="setting-row"><div><strong>最大工具调用次数</strong><p>每次任务的工具调用总数（1–40）。</p></div><input v-model.number="maxToolCalls" aria-label="最大工具调用次数" type="number" min="1" max="40" step="1"></div></template><template v-else><h3>检索默认设置</h3><p class="section-desc">仅影响新会话；已有会话保持各自设置。</p><p class="section-desc" v-if="retrievalModelStatus">Embedding 目录：{{ retrievalModelStatus.embedding_directory_available ? '可用' : '不可用' }} · Reranker 目录：{{ retrievalModelStatus.reranker_directory_available ? '可用' : '不可用' }}（仅检查目录，未验证模型加载）</p><div class="search-defaults"><label class="search-field"><span class="field-heading">文件类型 <HelpTip text="限制参与检索的文件类型；所有类型会搜索全部已索引类型。" /></span><select v-model="searchDefaultsDraft.language"><option value="">所有类型</option><option value="python">Python</option><option value="javascript">JavaScript</option><option value="typescript">TypeScript</option><option value="vue">Vue</option><option value="java">Java</option><option value="c">C</option><option value="cpp">C++</option><option value="markdown">Markdown</option><option value="api">API</option></select></label><label class="search-field"><span class="field-heading">检索方式 <HelpTip text="混合检索结合关键词和语义；BM25 按关键词匹配，向量检索按语义相似度匹配。" /></span><select v-model="searchDefaultsDraft.mode"><option value="auto">Auto（自动选择）</option><option value="hybrid">混合检索</option><option value="bm25">BM25稀疏检索</option><option value="vector">稠密向量检索</option></select></label><label class="search-field"><span class="field-heading">结果数量 <HelpTip text="最终最多返回的内容片段数。粗筛最多保留结果数量的 5 倍，且至少为 20 个。" /></span><input v-model.number="searchDefaultsDraft.topK" type="number" min="1" max="20"></label><div class="rerank-setting"><div><span class="field-heading">启用重排（Rerank） <HelpTip text="对粗筛候选重新评估相关性，再返回排名靠前的结果；可能增加处理时间。" /></span><p>对候选结果进行二次排序</p></div><label><input v-model="searchDefaultsDraft.rerank" type="checkbox" aria-label="启用重排"></label></div></div><label class="rerank-setting"><span>允许检索模型不可用时自动降级</span><input v-model="searchDefaultsDraft.allowFallback" type="checkbox" aria-label="允许自动降级"></label><div class="search-save-row"><span v-if="searchSaved" role="status">已保存为新会话默认值</span><span v-else-if="!Number.isInteger(Number(searchDefaultsDraft.topK)) || Number(searchDefaultsDraft.topK) < 1 || Number(searchDefaultsDraft.topK) > 20" class="search-save-error">结果数量须为 1–20 的整数</span><button type="button" :disabled="!Number.isInteger(Number(searchDefaultsDraft.topK)) || Number(searchDefaultsDraft.topK) < 1 || Number(searchDefaultsDraft.topK) > 20" @click="saveSearchDefaults">保存设置</button></div></template></div></div></section></div>
  </div>
</template>

<style>
* {
  box-sizing:border-box
}
body {
  margin:0;
  font-family:Inter,'Microsoft YaHei',system-ui,sans-serif
}
button,select,input,textarea {
  font:inherit
}
button {
  cursor:pointer
}
button:disabled {
  cursor:not-allowed;
  opacity:.5
}
.app {
  --bg:#fff;
  --side:#f7f8f7;
  --text:#202a26;
  --muted:#89958f;
  --line:#e7ece9;
  --hover:#e9efeb;
  --box:#fff;
  --accent:#3c725c;
  display:flex;
  height:100dvh;
  background:var(--bg);
  color:var(--text)
}
.app.dark {
  --bg:#1e2421;
  --side:#171c19;
  --text:#edf2ee;
  --muted:#9aa9a0;
  --line:#333e37;
  --hover:#2b3830;
  --box:#252e29;
  --accent:#97c5aa
}
.sidebar {
  width:258px;
  flex:none;
  background:var(--side);
  display:flex;
  flex-direction:column;
  padding:24px 14px 12px;
  border-right:1px solid var(--line)
}
.brand-row {
  display:flex;
  align-items:center;
  gap:10px;
  padding:0 9px 28px;
  font-size:16px;
  font-weight:700
}
.brand-mark,.welcome-symbol {
  display:grid;
  place-items:center;
  background:#315e50;
  color:white;
  border-radius:11px;
  font-size:22px
}
.brand-mark {
  width:33px;
  height:33px
}
.icon-btn {
  border:0;
  background:transparent;
  color:var(--muted);
  font-size:24px;
  line-height:1;
  padding:5px
}
.new-chat {
  display:flex;
  align-items:center;
  gap:10px;
  width:100%;
  border:1px solid var(--line);
  background:var(--box);
  color:var(--text);
  border-radius:9px;
  padding:10px 11px;
  font-weight:600;
  font-size:13px;
  text-align:left
}
.new-icon {
  font-size:21px;
  line-height:1;
  color:var(--accent)
}
.shortcut {
  margin-left:auto;
  color:var(--muted)
}
.side-label,.history-heading {
  font-size:10px;
  font-weight:700;
  color:var(--muted);
  letter-spacing:1px;
  margin:32px 10px 10px
}
.side-link {
  display:flex;
  align-items:center;
  gap:12px;
  padding:10px;
  border-radius:8px;
  font-size:13px
}
.active-link {
  background:var(--hover);
  color:var(--accent);
  font-weight:600
}
.link-count {
  margin-left:auto;
  font-size:11px
}
.history-heading {
  margin-top:30px
}
.history {
  overflow:auto;
  flex:1
}
.history-empty {
  padding:10px;
  color:var(--muted);
  font-size:12px
}
.history-item {
  display:flex;
  align-items:center;
  border-radius:8px
}
.history-item:hover,.history-item.selected {
  background:var(--hover)
}
.history-title {
  border:0;
  background:none;
  color:var(--text);
  padding:10px;
  display:flex;
  gap:10px;
  align-items:center;
  min-width:0;
  flex:1;
  text-align:left;
  font-size:12px
}
.history-title span:last-child {
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap
}
.chat-icon {
  color:var(--muted);
  font-size:15px
}
.delete-btn {
  border:0;
  background:none;
  color:var(--muted);
  font-size:19px;
  padding:0 10px;
  opacity:0
}
.history-item:hover .delete-btn,.delete-btn:focus {
  opacity:1
}
.sidebar-bottom {
  padding-top:15px;
  border-top:1px solid var(--line)
}
.profile {
  width:100%;
  display:flex;
  align-items:center;
  gap:10px;
  background:transparent;
  border:0;
  color:var(--text);
  text-align:left;
  padding:7px;
  border-radius:8px
}
.profile:hover {
  background:var(--hover)
}
.avatar {
  display:grid;
  place-items:center;
  width:32px;
  height:32px;
  border-radius:9px;
  background:#dbe9dc;
  color:#416d52;
  font-size:12px;
  font-weight:700
}
.profile-text {
  display:flex;
  flex:1;
  flex-direction:column;
  font-size:12px
}
.profile-text small {
  color:var(--muted);
  margin-top:3px;
  font-size:10px
}
.dots {
  font-weight:700;
  color:var(--muted)
}
.main {
  display:flex;
  flex:1;
  min-width:0;
  flex-direction:column
}
.topbar {
  height:70px;
  display:flex;
  align-items:center;
  justify-content:space-between;
  padding:0 34px;
  border-bottom:1px solid var(--line)
}
.top-left,.model-picker {
  display:flex;
  align-items:center;
  gap:10px
}
.model-picker select {
  appearance:none;
  border:0;
  background:transparent;
  color:var(--text);
  font-size:13px;
  font-weight:700;
  outline:none;
  max-width:220px
}
.model-picker select option {
  background:var(--box);
  color:var(--text)
}
.status-dot {
  width:7px;
  height:7px;
  background:#79b394;
  border-radius:50%
}
.chevron {
  color:var(--muted)
}
.model-tag {
  border:1px solid var(--line);
  border-radius:5px;
  color:var(--muted);
  font-size:10px;
  padding:2px 6px
}
.top-settings {
  background:transparent;
  border:1px solid var(--line);
  border-radius:8px;
  padding:7px 11px;
  color:var(--muted);
  font-size:12px;
  display:flex;
  gap:7px;
  align-items:center
}
.top-settings span:first-child {
  font-size:16px
}
.chat-scroll {
  flex:1;
  overflow:auto;
  display:flex;
  flex-direction:column
}
.welcome {
  width:min(760px,calc(100% - 48px));
  margin:auto;
  text-align:center;
  padding:40px 0
}
.welcome-symbol {
  width:56px;
  height:56px;
  border-radius:17px;
  font-size:30px;
  margin:0 auto 22px;
  box-shadow:0 8px 20px #3269502b
}
.eyebrow {
  font-size:10px;
  font-weight:700;
  letter-spacing:2px;
  color:#6c9b82
}
.welcome h1 {
  font-size:32px;
  letter-spacing:-1.5px;
  margin:12px 0
}
.welcome p {
  color:var(--muted);
  font-size:14px;
  margin:0
}
.suggestions {
  display:grid;
  grid-template-columns:repeat(3,1fr);
  gap:10px;
  margin-top:46px
}
.suggestions button {
  display:flex;
  align-items:flex-start;
  gap:10px;
  text-align:left;
  background:var(--box);
  color:var(--accent);
  border:1px solid var(--line);
  border-radius:10px;
  padding:16px 14px;
  font-size:16px
}
.suggestions button:hover {
  border-color:#91b5a2;
  background:var(--hover)
}
.suggestions button span {
  flex:1;
  color:var(--text);
  font-size:12px;
  font-weight:600
}
.suggestions small {
  display:block;
  color:var(--muted);
  font-size:10px;
  font-weight:400;
  margin-top:5px
}
.messages {
  width:min(760px,calc(100% - 48px));
  margin:0 auto;
  padding:38px 0
}
.conversation-kicker {
  font-size:11px;
  color:var(--muted);
  margin-bottom:36px;
  overflow:hidden;
  text-overflow:ellipsis;
  white-space:nowrap
}
.conversation-kicker span {
  padding:0 6px
}
.message {
  display:flex;
  gap:14px;
  margin-bottom:32px
}
.message-avatar {
  flex:none;
  width:31px;
  height:31px;
  border-radius:10px;
  display:grid;
  place-items:center;
  background:#315e50;
  color:white;
  font-size:19px
}
.user .message-avatar {
  background:#e4eee5;
  color:#557d62;
  font-size:11px;
  font-weight:700
}
.message-body {
  min-width:0;
  flex:1
}
.message-name {
  font-size:12px;
  font-weight:700;
  margin:3px 0 10px
}
.message-name span {
  font-size:10px;
  font-weight:400;
  color:var(--muted);
  margin-left:6px
}
.message-content {
  white-space:pre-wrap;
  overflow-wrap:anywhere;
  font-size:14px;
  line-height:1.8
}
.thinking {
  display:flex;
  align-items:center;
  gap:14px;
  font-size:12px;
  color:var(--muted)
}
.pulse {
  animation:pulse 1s infinite
}
@keyframes pulse {
  50% {
  opacity:.3
}

}
.composer-area {
  width:min(760px,calc(100% - 48px));
  margin:0 auto;
  padding-bottom:18px
}
.composer {
  border:1px solid var(--line);
  border-radius:14px;
  background:var(--box);
  padding:14px 14px 11px;
  box-shadow:0 6px 24px #1e45300b
}
.composer:focus-within {
  border-color:#91b8a1
}
.composer textarea {
  display:block;
  resize:none;
  width:100%;
  min-height:45px;
  max-height:160px;
  border:0;
  outline:0;
  background:transparent;
  color:var(--text);
  font-size:14px;
  line-height:1.5
}
.composer textarea::placeholder {
  color:#adb6b0
}
.composer-bottom {
  display:flex;
  align-items:center;
  justify-content:space-between
}
.composer-hint {
  font-size:10px;
  color:var(--muted);
  display:flex;
  gap:7px;
  align-items:center
}
.spark {
  color:var(--accent);
  font-size:15px
}
.send-button {
  width:34px;
  height:34px;
  border:0;
  border-radius:9px;
  background:#315e50;
  color:white;
  font-size:21px;
  line-height:1
}
.send-button:disabled {
  background:#e5ebe7;
  color:#adb8b0;
  opacity:1
}
.send-button.stop {
  font-size:13px
}
.disclaimer {
  text-align:center;
  color:var(--muted);
  font-size:10px;
  margin:10px 0 0
}
.error-message {
  font-size:12px;
  color:#b64646;
  background:#fff2f0;
  border-radius:8px;
  padding:9px 12px;
  margin-bottom:8px;
  display:flex;
  justify-content:space-between
}
.error-message button {
  border:0;
  background:none;
  color:inherit
}
.modal-backdrop,.mobile-scrim {
  position:fixed;
  inset:0;
  background:#0e1a14a8;
  z-index:5;
  display:grid;
  place-items:center
}
.settings-modal {
  width:min(670px,calc(100% - 28px));
  min-height:390px;
  background:var(--box);
  border:1px solid var(--line);
  border-radius:15px;
  box-shadow:0 20px 80px #0003
}
.modal-head {
  height:65px;
  padding:0 24px;
  display:flex;
  align-items:center;
  justify-content:space-between;
  border-bottom:1px solid var(--line)
}
.modal-head h2 {
  font-size:17px
}
.settings-layout {
  display:flex;
  min-height:325px
}
.settings-nav {
  width:165px;
  border-right:1px solid var(--line);
  padding:16px 10px
}
.settings-nav button {
  display:flex;
  gap:10px;
  width:100%;
  border:0;
  background:transparent;
  color:var(--muted);
  text-align:left;
  border-radius:7px;
  padding:10px;
  font-size:13px
}
.settings-nav button.chosen {
  background:var(--hover);
  color:var(--text);
  font-weight:600
}
.settings-content {
  flex:1;
  padding:24px 28px
}
.settings-content h3 {
  font-size:16px;
  margin:0
}
.section-desc {
  color:var(--muted);
  font-size:12px;
  margin:6px 0 23px
}
.setting-row {
  display:flex;
  align-items:center;
  justify-content:space-between;
  gap:15px;
  padding:17px 0;
  border-top:1px solid var(--line)
}
.setting-row strong {
  font-size:12px
}
.setting-row p {
  font-size:11px;
  color:var(--muted);
  margin:4px 0 0
}
.setting-row select,.setting-row input {
  background:var(--box);
  color:var(--text);
  border:1px solid var(--line);
  border-radius:7px;
  padding:7px;
  font-size:12px
}
.setting-row input {
  width:80px
}
.setting-note {
  font-size:11px;
  color:var(--muted)
}
.menu,.mobile-close,.mobile-scrim {
  display:none
}
@media(max-width:700px) {
  .sidebar {
  position:fixed;
  z-index:7;
  top:0;
  bottom:0;
  left:0;
  transform:translateX(-100%);
  transition:transform .2s;
  width:270px
}
.sidebar.open {
  transform:translateX(0)
}
.mobile-close {
  display:block;
  margin-left:auto
}
.mobile-scrim {
  display:block;
  z-index:6
}
.menu {
  display:block;
  font-size:19px
}
.topbar {
  padding:0 18px;
  height:60px
}
.suggestions {
  grid-template-columns:1fr;
  margin-top:28px
}
.suggestions button {
  padding:12px
}
.welcome h1 {
  font-size:27px
}
.welcome {
  padding:25px 0
}
.composer-area,.messages {
  width:calc(100% - 32px)
}
.settings-nav {
  width:110px
}
.settings-content {
  padding:20px 16px
}
.hint-divider,.composer-hint span:last-child {
  display:none
}
.delete-btn {
  opacity:1
}

}

</style>
<style>
/* Neutral dark palette and conversation alignment. */
.app.dark {
  --bg: #202020;
  --side: #171717;
  --text: #ececec;
  --muted: #a2a2a2;
  --line: #373737;
  --hover: #303030;
  --box: #292929;
  --accent: #c1c1c1;
}
.dark .brand-mark, .dark .welcome-symbol, .dark .send-button { background: #484848; }
.dark .status-dot { background: #a7a7a7; }
.dark .avatar { background: #383838; color: #dedede; }
.dark .eyebrow, .dark .spark { color: #aaa; }
.dark .suggestions button:hover, .dark .composer:focus-within { border-color: #777; }
.message.user { justify-content: flex-end; }
.message.user .message-body { flex: 0 1 auto; max-width: 78%; }
.message.user .message-name { text-align: right; }
.message.user .message-content { background: var(--hover); border-radius: 18px 18px 4px 18px; padding: 10px 15px; }
.message.assistant .message-body { max-width: 100%; }
.markdown { white-space: normal; }
.markdown > :first-child { margin-top: 0; }
.markdown > :last-child { margin-bottom: 0; }
.markdown p { margin: 0 0 1em; }
.markdown h1, .markdown h2, .markdown h3 { line-height: 1.4; margin: 1.25em 0 .6em; }
.markdown h1 { font-size: 1.35em; }
.markdown h2 { font-size: 1.23em; }
.markdown h3 { font-size: 1.1em; }
.markdown pre { background: var(--side); border: 1px solid var(--line); border-radius: 9px; padding: 14px; overflow: auto; }
.markdown code { font-family: Consolas, monospace; font-size: .9em; background: var(--hover); border-radius: 4px; padding: 2px 4px; }
.markdown pre code { padding: 0; background: transparent; }
.markdown a { color: var(--accent); text-decoration: underline; overflow-wrap: anywhere; }
.markdown blockquote { border-left: 3px solid var(--muted); margin-left: 0; padding-left: 14px; color: var(--muted); }
.markdown table { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; }
.markdown th, .markdown td { border: 1px solid var(--line); padding: 6px 10px; }
.model-picker { position: relative; border: 1px solid var(--line); background: var(--box); border-radius: 9px; padding: 8px 10px; transition: background .15s, border-color .15s; }
.model-picker:hover, .model-picker:focus-within { border-color: var(--muted); background: var(--hover); }
.model-picker select { cursor: pointer; padding-right: 4px; }
.model-picker .chevron { pointer-events: none; }
.app * { scrollbar-width: thin; scrollbar-color: #8886 transparent; }
.app *::-webkit-scrollbar { width: 8px; height: 8px; }
.app *::-webkit-scrollbar-track { background: transparent; }
.app *::-webkit-scrollbar-thumb { background: #8886; border: 2px solid transparent; background-clip: padding-box; border-radius: 8px; }
.app *::-webkit-scrollbar-thumb:hover { background-color: #888a; }
</style>

<style>
.model-picker {
  position: relative;
  padding: 0;
  border: 0;
  background: transparent;
}
.model-picker:hover, .model-picker:focus-within {
  background: transparent;
}
.model-trigger {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  max-width: 260px;
  padding: 0 12px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--box);
  color: var(--text);
  font-size: 13px;
  font-weight: 700;
  transition: background .15s, border-color .15s;
}
.model-trigger:hover, .model-trigger:focus-visible {
  background: var(--hover);
  border-color: var(--muted);
  outline: none;
}
.model-trigger-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.model-trigger .chevron {
  margin-left: 3px;
  font-size: 16px;
  transition: transform .15s;
}
.model-trigger .chevron.rotated { transform: rotate(180deg); }
.model-menu {
  position: absolute;
  top: calc(100% + 8px);
  left: 0;
  z-index: 4;
  min-width: 235px;
  max-width: min(320px, calc(100vw - 32px));
  padding: 6px;
  border: 1px solid var(--line);
  border-radius: 12px;
  background: var(--box);
  box-shadow: 0 12px 32px #0003;
}
.model-menu-heading {
  padding: 8px 10px;
  color: var(--muted);
  font-size: 11px;
  font-weight: 600;
}
.model-option {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 10px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--text);
  text-align: left;
}
.model-option:hover, .model-option:focus-visible {
  background: var(--hover);
  outline: none;
}
.model-option-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 9px;
  background: var(--hover);
  font-size: 17px;
}
.model-option-text { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 3px; }
.model-option-text strong { overflow: hidden; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.model-option-text small { color: var(--muted); font-size: 10px; }
.model-check { color: var(--accent); font-size: 15px; }
</style>
<style>
/* 图示暖棕色用于交互与强调；页面背景沿用现有主题。 */
.app {
  --accent: #87401d;
  --accent-ink: #87401d;
  --accent-soft: #f5e9e2;
}
.app.dark {
  --accent: #87401d;
  --accent-ink: #e3a17a;
  --accent-soft: #392920;
}
.brand-mark, .welcome-symbol, .dark .brand-mark, .dark .welcome-symbol,
.send-button:not(:disabled), .dark .send-button:not(:disabled) {
  background: var(--accent);
  color: #fff;
}
.status-dot, .dark .status-dot { background: var(--accent-ink); }
.active-link, .history-item.selected, .settings-nav button.chosen {
  background: var(--accent-soft);
  color: var(--accent-ink);
}
.active-link, .new-icon, .suggestions button, .spark, .dark .spark,
.eyebrow, .dark .eyebrow, .model-check, .markdown a { color: var(--accent-ink); }
.avatar, .dark .avatar { background: var(--accent-soft); color: var(--accent-ink); }
.suggestions button:hover, .dark .suggestions button:hover,
.composer:focus-within, .dark .composer:focus-within,
.model-trigger:hover, .model-trigger:focus-visible { border-color: var(--accent-ink); }
.welcome-symbol { box-shadow: 0 8px 20px #87401d30; }
</style>
<style>
.message.user .message-content {
  background: #87401d;
  color: #fff;
}
</style>

<style>
.composer-area { position: relative; }
.scroll-bottom {
  position: absolute;
  bottom: calc(100% + 12px);
  left: 50%;
  transform: translateX(-50%);
  width: 38px;
  height: 38px;
  border: 1px solid var(--line);
  border-radius: 50%;
  background: var(--box);
  color: var(--text);
  box-shadow: 0 3px 12px #0003;
  font-size: 20px;
  line-height: 1;
  z-index: 2;
}
.scroll-bottom:focus-visible { border-color: var(--accent-ink); color: var(--accent-ink); }
</style>

<style>
.app { display: grid; grid-template-columns: 258px minmax(0, 1fr); grid-template-rows: 48px minmax(0, 1fr); }
.app.sidebar-collapsed { grid-template-columns: 0 minmax(0, 1fr); }
.topbar { grid-column: 1 / -1; grid-row: 1; height: 48px; padding: 0 16px; background: var(--bg); }
.sidebar { grid-column: 1; grid-row: 2; width: 258px; min-height: 0; padding-top: 14px; overflow: hidden; }
.sidebar-collapsed .sidebar { visibility: hidden; width: 0; padding: 0; border: 0; }
.main { grid-column: 2; grid-row: 2; position: relative; min-height: 0; }
.sidebar-toggle { width: 32px; height: 32px; border: 0; border-radius: 7px; color: var(--muted); background: transparent; font-size: 17px; }
.sidebar-toggle:hover, .sidebar-toggle:focus-visible { color: var(--text); background: var(--hover); }
.top-brand { font-size: 14px; font-weight: 700; }
.composer-actions { display: flex; align-items: center; gap: 8px; }
.composer-actions .model-menu { top: auto; bottom: calc(100% + 8px); left: auto; right: 0; }
.composer-actions .model-trigger { min-height: 34px; font-size: 12px; }
.anchor-control { position: absolute; right: 20px; top: 45%; z-index: 3; }
.anchor-toggle { width: 34px; height: 34px; border: 1px solid var(--line); border-radius: 50%; background: var(--box); color: var(--muted); font-size: 17px; box-shadow: 0 3px 12px #0002; }
.anchor-toggle:hover, .anchor-toggle:focus-visible { color: var(--accent-ink); border-color: var(--accent-ink); }
.anchor-panel { position: absolute; top: 0; right: 44px; width: 240px; max-height: min(50vh, 400px); overflow: auto; padding: 8px; border: 1px solid var(--line); border-radius: 12px; background: var(--box); box-shadow: 0 10px 30px #0003; }
.anchor-heading { padding: 8px 10px; font-size: 11px; font-weight: 700; color: var(--muted); }
.anchor-item { display: flex; align-items: center; gap: 9px; width: 100%; padding: 9px; border: 0; border-radius: 7px; background: transparent; color: var(--text); text-align: left; font-size: 12px; }
.anchor-item:hover, .anchor-item:focus-visible { background: var(--hover); }
.anchor-item span:last-child { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.anchor-dot { flex: none; width: 6px; height: 6px; border-radius: 50%; background: var(--accent-ink); }
@media(max-width:700px) {
  .app, .app.sidebar-collapsed { grid-template-columns: minmax(0, 1fr); }
  .topbar { grid-column: 1; }
  .main { grid-column: 1; }
  .sidebar, .sidebar-collapsed .sidebar { visibility: visible; width: 270px; padding: 14px; border-right: 1px solid var(--line); top: 48px; }
  .anchor-control { right: 8px; }
  .composer-hint { display: none; }
  .composer-bottom { justify-content: flex-end; }
}
</style>

<style>
.anchor-rail {
  position: absolute;
  z-index: 3;
  left: 8px;
  top: 50%;
  transform: translateY(-50%);
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  max-height: min(70%, 520px);
  overflow-y: auto;
  overflow-x: visible;
  scrollbar-width: none;
}
.anchor-rail::-webkit-scrollbar { display: none; }
.anchor-entry { position: static; flex: none; }
.anchor-tick { display: flex; align-items: center; width: 42px; height: 16px; padding: 0 4px; border: 0; background: transparent; }
.anchor-tick span { display: block; width: 11px; height: 3px; background: var(--muted); opacity: .5; transition: width .15s, opacity .15s; }
.anchor-tick:hover span, .anchor-tick:focus-visible span, .anchor-tick.current span { width: 34px; background: var(--text); opacity: 1; }
.anchor-tick:focus-visible { outline: 1px solid var(--accent-ink); outline-offset: -1px; }
.anchor-preview {
  display: none;
  position: fixed;
  left: 55px;
  top: 50%;
  transform: translateY(-50%);
  width: min(360px, calc(100vw - 100px));
  padding: 15px;
  border: 1px solid var(--line);
  border-radius: 14px;
  background: var(--box);
  box-shadow: 0 8px 30px #0004;
  pointer-events: none;
}
.anchor-entry:hover .anchor-preview, .anchor-entry:focus-within .anchor-preview { display: block; }
.anchor-preview-title, .anchor-preview-reply { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; overflow-wrap: anywhere; }
.anchor-preview-title { -webkit-line-clamp: 2; font-size: 13px; font-weight: 700; color: var(--text); }
.anchor-preview-reply { -webkit-line-clamp: 3; margin-top: 7px; font-size: 12px; line-height: 1.5; color: var(--muted); }
@media (max-width: 700px) { .anchor-rail { left: 1px; } .anchor-tick { width: 28px; } .anchor-tick:hover span, .anchor-tick.current span { width: 22px; } .anchor-preview { left: 36px; width: min(260px, calc(100vw - 65px)); } }
</style>

<style>
.anchor-rail { height: min(70%, 520px, calc(var(--anchor-count) * 16px)); overflow: visible; }
.anchor-entry { flex: 1 1 0; min-height: 0; }
.anchor-tick { height: 100%; min-height: 3px; }
</style>

<style>
.anchor-entry.preview-hidden .anchor-preview { display: none; }
</style>

<style>
.app:has(.knowledge-panel) { grid-template-columns: 258px minmax(0, 1fr) 300px; }
.app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: 0 minmax(0, 1fr) 300px; }
.knowledge-panel { grid-column: 3; grid-row: 2; }
.nav-group { font-size: 12px; color: var(--muted); padding: 8px; }
.nav-group summary { cursor: pointer; padding: 5px 0; }.nav-group summary button,.pin-btn{background:none;border:0;color:var(--muted);cursor:pointer}.pin-btn{font-size:16px}.nav-group details{padding-left:12px}.nav-group .history-title{width:100%}.history{max-height:35vh}.project-header{display:flex;justify-content:space-between;align-items:center;padding:6px 20px;color:var(--muted);font-size:12px}.project-header button,.composer-hint button,.scope-label button{border:0;background:transparent;color:var(--accent-ink);cursor:pointer}.sources{margin-top:14px;font-size:12px;color:var(--muted)}.sources button{display:block;border:0;background:transparent;color:var(--accent-ink);padding:5px;cursor:pointer;text-align:left}.search-settings{font-size:11px;color:var(--muted);margin-bottom:8px}.search-settings input,.search-settings select{max-width:130px;background:var(--box);color:var(--text);border:1px solid var(--line);border-radius:5px;padding:4px;margin:3px}.search-settings input[type=number]{width:55px}.scope-label{font-size:11px;color:var(--accent-ink);margin-bottom:6px}@media(max-width:900px){.app:has(.knowledge-panel),.app.sidebar-collapsed:has(.knowledge-panel){grid-template-columns:258px minmax(0,1fr)}.app.sidebar-collapsed:has(.knowledge-panel){grid-template-columns:0 minmax(0,1fr)}.knowledge-panel{grid-column:2}}@media(max-width:700px){.app:has(.knowledge-panel),.app.sidebar-collapsed:has(.knowledge-panel){grid-template-columns:minmax(0,1fr)}.knowledge-panel{grid-column:1}.composer-hint{display:flex}}
</style>

<style>
.markdown .citation { color: var(--accent-ink); background: var(--accent-soft); border: 0; border-radius: 4px; padding: 0 3px; cursor: pointer; }
</style>

<style>
.nav-scroll { flex: 1; min-height: 0; overflow-y: auto; }
.sidebar-bottom { margin-top: auto; flex: none; }
.app:has(.knowledge-panel) { grid-template-columns: 258px minmax(0, 1fr) 320px; }
.app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: 0 minmax(0, 1fr) 320px; }
.knowledge-panel { margin: 12px 12px 12px 0; width: auto !important; border: 1px solid var(--line) !important; border-radius: 14px; }
.project-header { justify-content: space-between; }
.project-header button { margin-left: auto; }
.add-menu-wrap { position: relative; }
.composer-hint .add-trigger { display: grid; place-items: center; width: 36px; height: 36px; padding: 0; border: 1px solid var(--line); border-radius: 50%; color: var(--text); font-size: 24px; line-height: 1; }
.add-trigger:hover { background: var(--hover); }
.add-menu { position: absolute; left: 0; bottom: calc(100% + 8px); min-width: 155px; padding: 5px; border: 1px solid var(--line); border-radius: 10px; background: var(--box); box-shadow: 0 8px 25px #0003; z-index: 4; }
.composer-hint .add-menu button { width: 100%; padding: 10px; text-align: left; border-radius: 6px; color: var(--text); font-size: 12px; white-space: nowrap; }
.add-menu button:hover { background: var(--hover); }
.confirm-dialog { width: min(380px, calc(100% - 32px)); padding: 24px; border: 1px solid var(--line); border-radius: 16px; background: var(--box); color: var(--text); box-shadow: 0 20px 60px #0004; }
.confirm-dialog h2 { margin: 0; font-size: 17px; }.confirm-dialog p { color: var(--muted); font-size: 13px; margin: 12px 0 24px; }.confirm-dialog div { display: flex; justify-content: flex-end; gap: 10px; }.confirm-dialog button { border: 1px solid var(--line); border-radius: 8px; padding: 8px 16px; background: var(--box); color: var(--text); }.confirm-dialog .confirm-delete { background: #a33c35; color: white; border-color: #a33c35; }
@media(max-width:900px){.app:has(.knowledge-panel){grid-template-columns:258px minmax(0,1fr)}.app.sidebar-collapsed:has(.knowledge-panel){grid-template-columns:0 minmax(0,1fr)}.knowledge-panel{margin:12px!important;right:0!important;top:0!important;bottom:0!important}}
@media(max-width:700px){.app:has(.knowledge-panel),.app.sidebar-collapsed:has(.knowledge-panel){grid-template-columns:minmax(0,1fr)}}
</style>

<style>
.app:has(.knowledge-panel) { grid-template-columns: 258px minmax(0, 1fr) var(--knowledge-width); }
.app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: 0 minmax(0, 1fr) var(--knowledge-width); }
.knowledge-resizer { grid-column: 3; grid-row: 2; z-index: 6; width: 12px; margin-left: -6px; cursor: col-resize; touch-action: none; }
.knowledge-resizer::after { content: ''; display: block; width: 3px; height: 48px; margin: calc(50vh - 48px) auto 0; border-radius: 3px; background: var(--muted); opacity: 0; transition: opacity .15s; }
.knowledge-resizer:hover::after, .knowledge-resizer:focus-visible::after { opacity: .65; }
body.resizing-knowledge, body.resizing-knowledge * { cursor: col-resize !important; user-select: none !important; }
.project-header { flex: none; min-height: 52px; padding: 8px 24px; border-bottom: 1px solid var(--line); background: var(--bg); }
.project-heading { display: flex; align-items: center; gap: 10px; min-width: 0; }
.project-heading-label { color: var(--muted); font-size: 11px; }
.project-heading-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text); font-size: 13px; font-weight: 600; }
.project-header .knowledge-toggle { display: inline-flex; align-items: center; gap: 7px; padding: 7px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--box); color: var(--muted); font-size: 12px; white-space: nowrap; }
.project-header .knowledge-toggle:hover, .project-header .knowledge-toggle:focus-visible { background: var(--hover); color: var(--text); }
.anchor-tick.current span { width: 11px; background: var(--accent-ink); opacity: 1; }
.anchor-tick:hover span, .anchor-tick:focus-visible span { width: 34px; background: var(--text); opacity: 1; }
@media(max-width:900px) {
  .app:has(.knowledge-panel) { grid-template-columns: 258px minmax(0, 1fr); }
  .app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: 0 minmax(0, 1fr); }
  .knowledge-panel { width: min(var(--knowledge-width), calc(100vw - 24px)) !important; }
  .knowledge-resizer { position: fixed; top: 60px; bottom: 12px; right: min(var(--knowledge-width), calc(100vw - 24px)); margin: 0 -6px 0 0; }
}
@media(max-width:700px) {
  .app:has(.knowledge-panel), .app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: minmax(0, 1fr); }
  .project-header { padding: 8px 14px; }
  .anchor-tick.current span { width: 11px; }
  .anchor-tick:hover span, .anchor-tick:focus-visible span { width: 22px; }
}
</style>

<style>
.app { grid-template-columns: var(--sidebar-width) minmax(0, 1fr); }
.app:has(.knowledge-panel) { grid-template-columns: var(--sidebar-width) minmax(0, 1fr) var(--knowledge-width); }
.sidebar { width: var(--sidebar-width); }
.sidebar-resizer { grid-column: 1; grid-row: 2; justify-self: end; width: 12px; margin-right: -6px; z-index: 6; cursor: col-resize; touch-action: none; }
.sidebar-resizer::after { content: ''; display: block; width: 3px; height: 48px; margin: calc(50vh - 48px) auto 0; border-radius: 3px; background: var(--muted); opacity: 0; }
.sidebar-resizer:hover::after, .sidebar-resizer:focus-visible::after { opacity: .65; }
.project-name { display: block; width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; text-align: left; padding: 9px 10px; color: var(--text); background: transparent; border: 0; border-radius: 7px; font-size: 12px; cursor: pointer; }
.project-name:hover, .project-name:focus-visible { background: var(--hover); }
.project-conversations { padding-left: 14px; }
.nav-group summary button { float: right; opacity: 0; }
.nav-group summary:hover button, .nav-group summary:focus-within button { opacity: 1; }
@media(max-width:900px) { .app:has(.knowledge-panel) { grid-template-columns: var(--sidebar-width) minmax(0,1fr); } }
@media(max-width:700px) { .app, .app:has(.knowledge-panel), .app.sidebar-collapsed:has(.knowledge-panel) { grid-template-columns: minmax(0,1fr); } .sidebar-resizer { display: none; } .sidebar { width: min(var(--sidebar-width), 85vw) !important; } }
</style>

<style>
.sidebar { padding: 12px 8px 10px; }
.new-chat { display: flex; gap: 13px; padding: 10px 14px; min-height: 44px; border: 0; border-radius: 9px; background: transparent; box-shadow: none; font-size: 14px; font-weight: 500; }
.new-chat:hover { background: var(--hover); }
.new-chat-icon { width: 20px; height: 20px; flex: none; }
.nav-group { padding: 0; margin-top: 27px; }
.nav-group summary { display: flex; align-items: center; min-height: 34px; padding: 4px 14px; font-size: 13px; font-weight: 500; color: var(--muted); list-style: none; user-select: none; }
.nav-group summary::-webkit-details-marker { display: none; }
.project-group > summary::after { content: '⌄'; margin-left: 6px; font-size: 15px; }
.project-group:not([open]) > summary::after { transform: rotate(-90deg); }
.nav-group summary button { margin-left: auto; float: none; order: 2; font-size: 18px; }
.project-entry { margin-top: 6px; }
.project-name { display: flex; align-items: center; gap: 12px; padding: 9px 14px; font-size: 14px; font-weight: 500; }
.project-name svg { width: 20px; height: 20px; flex: none; }
.project-name span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.project-conversations { padding-left: 26px; }
.history-empty { padding-left: 14px; }
</style>

<style>
.project-group > summary::after { content: none; }
.nav-chevron { width: 14px; height: 14px; margin-left: 6px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; transition: transform .15s; }
.project-group:not([open]) .nav-chevron { transform: rotate(-90deg); }
.nav-group summary button[data-tip] { position: relative; width: 28px; height: 28px; border-radius: 7px; line-height: 1; }
.nav-group summary button[data-tip]:hover { background: var(--hover); color: var(--text); }
[data-tip]::before { content: attr(data-tip); position: absolute; right: 0; top: calc(100% + 5px); z-index: 10; padding: 6px 9px; border: 1px solid var(--line); border-radius: 7px; background: var(--box); color: var(--text); box-shadow: 0 5px 18px #0003; white-space: nowrap; font-size: 11px; font-weight: 400; opacity: 0; pointer-events: none; transition: opacity .12s; }
[data-tip]:hover::before, [data-tip]:focus-visible::before { opacity: 1; }
.search-settings .select { margin: 3px; }
</style>
<style>
/* 项目会话保留文字缩进，背景与其他会话左侧对齐。 */
.project-conversations { padding-left: 0; }
.project-conversations .chat-title { padding-left: 40px; }
</style>


<style>
.composer-area { z-index: 2; }
.search-settings { position: relative; margin: 0 0 8px; padding: 10px 14px; border: 1px solid var(--line); border-radius: 12px; background: var(--box); font-size: 12px; }
.search-settings summary { cursor: pointer; color: var(--text); font-weight: 600; }
.search-controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding-top: 10px; }
.search-controls input, .search-controls .select { margin: 0; }
.search-controls input:not([type=checkbox]) { min-height: 32px; padding: 6px 9px; }
.search-controls input:first-child { flex: 1 1 180px; max-width: none; min-width: 0; }
.search-controls label { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
</style>

<style>
.search-settings { padding: 0; }
.search-settings summary { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:12px 14px; list-style:none; }
.search-settings summary::-webkit-details-marker { display:none; }
.search-settings summary small { margin-left:8px; color:var(--muted); font-weight:400; }
.search-chevron { font-size:18px; color:var(--muted); transition:transform .15s; }
.search-settings[open] .search-chevron { transform:rotate(180deg); }
.search-controls, .search-defaults { display:grid; grid-template-columns: repeat(3,minmax(0,1fr)); gap:12px; padding: 12px 14px 14px; border-top:1px solid var(--line); }
.search-defaults { padding:12px 0; }
.search-field { display:flex; flex-direction:column; align-items:stretch; gap:5px; min-width:0; color:var(--muted); font-size:12px; }
.search-field.path-field { grid-column:1 / -1; }
.search-field input, .search-field select, .search-settings .search-field input, .search-settings .search-field select { width:100%; max-width:none; min-width:0; min-height:36px; margin:0; padding:7px 9px; border:1px solid var(--line); border-radius:7px; background:var(--box); color:var(--text); font:inherit; }
.search-field small { color:var(--muted); line-height:1.4; }
.rerank-field { display:flex; align-items:center; gap:6px; color:var(--text); font-size:12px; }
@media(max-width:600px) { .search-controls, .search-defaults { grid-template-columns:repeat(2,minmax(0,1fr)); } }
</style>

<style>
.composer-hint { position:relative; }
.search-settings { position:relative; margin:0; padding:0; border:0; background:transparent; }
.search-settings summary { display:flex; gap:6px; padding:7px 9px; border-radius:8px; color:var(--muted); font-size:12px; font-weight:500; white-space:nowrap; }
.search-settings summary:hover, .search-settings[open] summary { background:var(--hover); color:var(--text); }
.search-chevron { font-size:15px; line-height:1; }
.search-popover { position:absolute; left:0; bottom:calc(100% + 12px); z-index:20; width:min(380px, calc(100vw - 56px)); padding:14px; border:1px solid var(--line); border-radius:12px; background:var(--box); box-shadow:0 12px 36px #0004; }
.search-popover-title { color:var(--text); font-size:13px; font-weight:600; }
.search-popover-title small { margin-left:6px; color:var(--muted); font-size:11px; font-weight:400; }
.search-popover .search-controls { padding:12px 0 0; margin-top:10px; grid-template-columns:repeat(2,minmax(0,1fr)); }
.search-popover .search-field { text-align:left; }
@media(max-width:600px) { .keyboard-hint { display:none; } }
</style>


<style>
.search-popover { width:min(620px, calc(100vw - 56px)); }
.search-popover .search-controls { display:grid; grid-template-columns:minmax(0,1.15fr) minmax(0,1.15fr) minmax(70px,.7fr) auto; gap:10px; align-items:end; }
.search-popover .path-field { grid-column:1 / -1; }
.search-popover .search-field { align-items:stretch; text-align:left; }
.search-popover .search-field small { display:none; }
.search-popover .rerank-field { min-height:36px; justify-content:flex-start; white-space:nowrap; }
.search-popover .rerank-field input { flex:none; margin:0; }
@media(max-width:500px) { .search-popover .search-controls { grid-template-columns:minmax(0,1fr) minmax(0,1fr) 58px auto; gap:5px; } .search-popover .search-field input, .search-popover .search-field select { padding:6px 4px; } .search-popover .rerank-field { font-size:11px; gap:3px; } }
</style>

<style>
.search-settings summary, .search-settings summary:hover, .search-settings[open] summary { color:#ed8e5c; }
.model-trigger .chevron { display:block; flex:none; width:14px; height:14px; margin-left:4px; fill:none; stroke:currentColor; stroke-width:1.8; stroke-linecap:round; stroke-linejoin:round; }
</style>

<style>
.search-defaults { grid-template-columns:repeat(2,minmax(0,1fr)); gap:20px 16px; padding:20px 0; }
.search-defaults .search-field { gap:8px; text-align:left; }
.field-heading { display:inline-flex; align-items:center; gap:6px; color:var(--text); font-size:13px; font-weight:600; }
.help-tip { position:relative; display:inline-flex; align-items:center; justify-content:center; width:15px; height:15px; border:1px solid var(--muted); border-radius:50%; color:var(--muted); font-size:10px; font-weight:600; cursor:help; }
.help-tip::after { content:attr(data-help); position:absolute; bottom:calc(100% + 8px); left:0; z-index:30; width:220px; padding:9px 11px; border:1px solid var(--line); border-radius:8px; background:var(--box); color:var(--text); box-shadow:0 8px 24px #0004; font-size:12px; font-weight:400; line-height:1.5; white-space:normal; pointer-events:none; opacity:0; visibility:hidden; }
.help-tip:hover::after, .help-tip:focus::after { opacity:1; visibility:visible; }
.rerank-setting { grid-column:1 / -1; display:flex; align-items:center; justify-content:space-between; gap:16px; padding:14px; border:1px solid var(--line); border-radius:9px; }
.rerank-setting p { margin:5px 0 0; color:var(--muted); font-size:12px; }
.rerank-setting input { accent-color:var(--accent-ink); width:16px; height:16px; }
@media(max-width:600px) { .search-defaults { grid-template-columns:1fr; } .rerank-setting { grid-column:auto; } .help-tip::after { width:min(220px, 50vw); } }
</style>

<style>
.model-trigger, .model-trigger:hover { border-color:transparent; }
.search-settings summary { border:0; }
.model-trigger:focus-visible, .search-settings summary:focus-visible { outline:2px solid var(--accent-ink); outline-offset:2px; }
</style>

<style>
.heading-actions{display:flex;align-items:center;gap:8px;flex:none}.conversation-heading-name{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text);font-size:13px;font-weight:600}.heading-divider{color:var(--muted)}
</style>

<style>
.rename-dialog{position:relative;width:min(480px,calc(100vw - 40px));padding:24px;border:1px solid var(--line);border-radius:20px;background:var(--box);color:var(--text);box-shadow:0 18px 60px #0004}.rename-dialog h2{margin:0;font-size:20px;line-height:1.4}.rename-dialog p{margin:6px 0 18px;color:var(--muted);font-size:14px}.rename-close{position:absolute;right:20px;top:18px;border:0;background:transparent;color:var(--muted);font-size:22px;cursor:pointer}.rename-dialog input{box-sizing:border-box;width:100%;height:42px;padding:0 12px;border:1px solid var(--line);border-radius:8px;outline:none;background:var(--box);color:var(--text);font:inherit}.rename-dialog input:focus{border-color:var(--accent-ink)}.rename-actions{display:flex;justify-content:flex-end;gap:10px;margin-top:16px}.rename-actions button{min-width:72px;padding:8px 18px;border:1px solid var(--line);border-radius:999px;font:inherit;cursor:pointer}.rename-cancel{background:transparent;color:var(--text)}.rename-save{background:var(--text);color:var(--box);border-color:var(--text)!important}.rename-actions button:disabled{opacity:.45;cursor:not-allowed}
</style>

<style>
.top-left{width:var(--sidebar-width);gap:8px}.top-brand{margin-right:auto}.sidebar-search-button,.sidebar-toggle{display:flex;align-items:center;justify-content:center;width:32px;height:32px;padding:7px;border:0;border-radius:7px;background:transparent;color:var(--muted);cursor:pointer}.sidebar-search-button:hover,.sidebar-toggle:hover{background:var(--hover);color:var(--text)}.sidebar-search-button svg,.sidebar-toggle svg,.search-dialog-input svg{width:19px;height:19px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.sidebar-collapsed .top-left{width:auto}.sidebar-collapsed .top-brand,.sidebar-collapsed .sidebar-search-button{display:none}.nav-group:not([open]) > summary .nav-chevron{transform:rotate(-90deg)}.search-overlay{position:fixed;inset:0;z-index:2000;display:flex;justify-content:center;align-items:flex-start;padding:12vh 20px 20px;background:#0006}.search-dialog{display:flex;flex-direction:column;width:min(760px,100%);max-height:72vh;border:1px solid var(--line);border-radius:16px;background:var(--box);color:var(--text);box-shadow:0 18px 60px #0005;overflow:hidden}.search-dialog-input{display:flex;align-items:center;gap:12px;padding:16px 18px;border-bottom:1px solid var(--line);color:var(--muted)}.search-dialog-input input{flex:1;min-width:0;border:0;outline:0;background:transparent;color:var(--text);font-size:16px}.search-dialog-input button{border:0;background:transparent;color:var(--muted);font-size:22px;cursor:pointer}.search-results{overflow:auto;padding:8px}.search-section-title{padding:12px 10px 5px;color:var(--muted);font-size:12px}.search-result{display:flex;align-items:center;gap:12px;width:100%;padding:10px;border:0;border-radius:8px;background:transparent;color:var(--text);text-align:left;cursor:pointer}.search-result:hover,.search-result:focus-visible{background:var(--hover)}.search-result:disabled{opacity:.5;cursor:not-allowed}.search-result-icon{width:18px;color:var(--muted);font-size:18px;text-align:center}.search-result-name{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.search-result-meta{max-width:35%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--muted);font-size:12px}.search-empty{padding:0 10px;color:var(--muted);font-size:12px}.search-tabs{display:flex;gap:5px;padding:8px;border-top:1px solid var(--line)}.search-tabs button{padding:7px 13px;border:0;border-radius:20px;background:transparent;color:var(--muted);cursor:pointer}.search-tabs button.chosen,.search-tabs button:hover{background:var(--hover);color:var(--text)}@media(max-width:700px){.top-left{width:auto}.top-brand{margin-right:0}.sidebar-search-button{order:2}.sidebar-toggle{order:0}.top-brand{order:1}}
</style>

<style>
.sidebar{grid-row:1 / 3;padding-top:0}.sidebar-brand{height:48px;min-height:48px;display:flex;align-items:center;justify-content:space-between;padding:0 8px 0 14px;color:var(--text);font-size:14px;font-weight:700}.topbar{grid-column:2;display:flex;align-items:center;justify-content:space-between;min-width:0;gap:12px;padding:0 20px;border-bottom:1px solid var(--line)}.main-header-left{display:flex;align-items:center;min-width:0;gap:14px}.main-header-left .project-heading{min-width:0}.topbar .heading-actions{margin-left:auto}.topbar .knowledge-toggle{display:inline-flex;align-items:center;gap:7px;padding:7px 10px;border:1px solid var(--line);border-radius:8px;background:var(--box);color:var(--muted);font-size:12px;white-space:nowrap;cursor:pointer}.topbar .knowledge-toggle:hover{background:var(--hover);color:var(--text)}@media(max-width:700px){.topbar{grid-column:1;padding:0 12px}.sidebar,.sidebar-collapsed .sidebar{top:0;padding-top:0}.sidebar-brand{height:48px;min-height:48px}.topbar .knowledge-toggle{padding:6px;font-size:11px}.main-header-left{gap:8px}}
</style>

<style>
@media(min-width:901px){.app:has(.knowledge-panel) .topbar{grid-column:2 / -1}}
</style>

<style>
.setting-row input[type=checkbox]{width:17px;height:17px;accent-color:var(--accent-ink);flex:none}.setting-row select{max-width:55%;min-width:125px}.setting-row p{max-width:340px;line-height:1.5}.settings-content{overflow-y:auto}.topbar .conversation-tooltip{z-index:1001}.nav-group summary button[data-tip]::before{top:calc(100% + 6px);padding:6px 9px;font-size:11px;line-height:1.4}
</style>

<style>
.chat-scroll{min-height:0}.composer-area{flex:none}.knowledge-panel{min-height:0}.composer-project{display:inline-flex;align-items:center;gap:7px;max-width:100%;margin:0 0 10px;padding:4px 7px 4px 9px;border:1px solid var(--line);border-radius:8px;background:var(--side);color:var(--muted);font-size:12px}.composer-project-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text)}.composer-project button{display:flex;align-items:center;justify-content:center;width:20px;height:20px;padding:0;border:0;border-radius:5px;background:transparent;color:var(--muted);font-size:16px;cursor:pointer}.composer-project button:hover{background:var(--hover);color:var(--text)}.composer-project button:disabled{opacity:.5;cursor:not-allowed}
</style>

<style>
.add-menu{min-width:200px;max-width:min(300px,calc(100vw - 48px))}.add-menu-heading,.add-menu-empty{padding:8px 10px;color:var(--muted);font-size:11px}.add-project-list{max-height:180px;overflow:auto;border-bottom:1px solid var(--line);margin-bottom:4px}.composer-hint .add-project-list button{display:flex;justify-content:space-between;align-items:center;gap:12px}.add-project-name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
</style>

<style>
.search-defaults .rerank-setting{grid-column:auto;align-self:end;min-height:54px}.search-save-row{display:flex;align-items:center;justify-content:flex-end;gap:12px;padding-top:8px;color:var(--muted);font-size:12px}.search-save-row button,.move-add{padding:9px 16px;border:0;border-radius:8px;background:var(--accent);color:#fff;cursor:pointer}.search-save-row button:disabled{opacity:.45;cursor:not-allowed}.search-save-error{color:#d96b5f}.move-dialog{width:min(440px,calc(100vw - 40px));padding:22px;border:1px solid var(--line);border-radius:16px;background:var(--box);color:var(--text);box-shadow:0 18px 60px #0004}.move-dialog-head{display:flex;align-items:center;justify-content:space-between}.move-dialog-head h2{margin:0;font-size:18px}.move-dialog-head button{border:0;background:transparent;color:var(--muted);font-size:22px;cursor:pointer}.move-dialog p{color:var(--muted);font-size:12px}.move-dialog input{box-sizing:border-box;width:100%;padding:9px;border:1px solid var(--line);border-radius:8px;background:var(--side);color:var(--text)}.move-list{max-height:260px;overflow:auto;margin:10px 0}.move-list button{display:flex;justify-content:space-between;align-items:center;width:100%;padding:10px;border:0;border-radius:7px;background:transparent;color:var(--text);text-align:left;cursor:pointer}.move-list button:hover{background:var(--hover)}.move-list small{color:var(--muted)}.move-add{width:100%}@media(max-width:600px){.search-defaults .rerank-setting{grid-column:auto}}
</style>

<style>
.settings-modal{height:min(620px,calc(100dvh - 32px));min-height:0;display:flex;flex-direction:column;overflow:hidden}.settings-modal .modal-head{flex:none}.settings-layout{flex:1;min-height:0}.settings-nav{flex:none;overflow-y:auto}.settings-content{min-width:0;min-height:0;overflow:auto;overscroll-behavior:contain}.help-tip::after{display:none}.move-remove{display:block;width:100%;margin:0 0 10px;padding:9px 12px;border:1px solid var(--line);border-radius:8px;background:var(--box);color:var(--text);text-align:left;cursor:pointer}.move-remove:hover{background:var(--hover)}.conversation-tooltip,.conversation-menu{z-index:3000;opacity:1}.search-popover,.add-menu,.model-menu,.anchor-preview{opacity:1}.search-popover{max-width:calc(100vw - 32px);box-sizing:border-box}@media(max-width:700px){.settings-modal{height:calc(100dvh - 32px)}.settings-layout{min-height:0}.settings-nav{width:100px}}
</style>

<style>
.rename-search-content{padding-bottom:16px}.rename-search-hint{margin:2px 10px;color:var(--muted);font-size:12px}.rename-search-actions{justify-content:flex-end}.rename-search-actions button:disabled{opacity:.45;cursor:not-allowed}
</style>

<style>
.response-time{padding:0 0 9px;margin-bottom:10px;border-bottom:1px solid var(--line);color:var(--muted);font-size:12px}.waiting-status{display:flex;align-items:center;gap:9px;color:var(--muted);font-size:13px}.waiting-spinner{width:13px;height:13px;border:2px solid var(--line);border-top-color:var(--accent-ink);border-radius:50%;animation:wait-spin .8s linear infinite}@keyframes wait-spin{to{transform:rotate(360deg)}}.send-button,.send-button.stop{border-radius:50%;aspect-ratio:1;display:inline-flex;align-items:center;justify-content:center}.send-button:hover,.send-button.stop:hover{filter:none;transform:none;box-shadow:none}
</style>

<style>
.send-button:not(:disabled),.dark .send-button:not(:disabled),.send-button.stop{background:#292929;color:#fff;border:0}.send-button svg{width:20px;height:20px;display:block}.send-button:disabled{background:var(--hover);color:var(--muted)}
</style>

<style>
.composer,.composer:focus-within,.dark .composer:focus-within{border:1px solid var(--line);border-radius:22px;background:var(--box);box-shadow:0 2px 10px #0000000c;padding:16px 16px 12px}.composer-project{margin:0 0 8px 4px;background:transparent;border-color:var(--line)}
</style>

<style>
.message-tools{display:flex;align-items:center;gap:6px;min-height:28px;margin-top:5px;color:var(--muted);font-size:11px;opacity:0;visibility:hidden;transition:opacity .12s}.message:hover .message-tools,.message:focus-within .message-tools{opacity:1;visibility:visible}.message.user .message-tools{justify-content:flex-end}.message-tools button{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;padding:5px;border:0;border-radius:6px;background:transparent;color:var(--muted);cursor:pointer}.message-tools button:hover,.message-tools button:focus-visible{background:var(--hover);color:var(--text)}.message-tools button:disabled{opacity:.5;cursor:not-allowed}.message-tools svg{width:17px;height:17px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}@media(hover:none){.message-tools{opacity:1;visibility:visible}}
</style>

<style>
.message-edit{width:min(720px,75vw);padding:14px;border-radius:18px;background:var(--hover)}.message-edit textarea{display:block;width:100%;min-height:70px;resize:vertical;border:0;outline:0;background:transparent;color:var(--text);font:inherit;line-height:1.6}.message-edit-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:10px}.message-edit-actions button{padding:7px 14px;border:1px solid var(--line);border-radius:9px;background:var(--box);color:var(--text);cursor:pointer}.message-edit-actions button[type=submit]{background:var(--text);color:var(--box)}.message-edit-actions button:disabled{opacity:.5;cursor:not-allowed}
</style>

<style>
.message.user .message-body:has(.message-edit){width:min(720px,78%);max-width:78%;margin-left:auto}.message-edit{box-sizing:border-box;width:100%;height:160px;display:flex;flex-direction:column;padding:12px 14px}.message-edit textarea{box-sizing:border-box;flex:1;min-height:0;resize:none;overflow-y:auto}.message-edit-actions{flex:none;margin-top:6px;gap:6px}.message-edit-actions button{padding:5px 10px;font-size:12px;line-height:1.3;border-radius:7px}@media(max-width:700px){.message.user .message-body:has(.message-edit){width:90%;max-width:90%}}
</style>

<style>
.retrieval-details{margin:0 0 12px;padding:9px 12px;border:1px solid var(--line);border-radius:10px;background:var(--side);color:var(--muted);font-size:12px}.retrieval-details summary{display:flex;justify-content:space-between;align-items:center;gap:12px;cursor:pointer;list-style:none}.retrieval-details summary::-webkit-details-marker{display:none}.retrieval-details summary::after{content:'⌄';font-size:16px;line-height:1;transition:transform .15s}.retrieval-details[open] summary::after{transform:rotate(180deg)}.retrieval-details summary span{margin-left:auto;font-size:11px}.thinking{max-width:100%}.thinking .progress-log{margin-left:2px}
</style>

<style>
.message-interrupted{margin:0 0 10px;color:var(--muted);font-size:12px}.message-tools .conversation-tooltip{opacity:1}
</style>

<style>
.thinking{display:flex;flex-direction:column;align-items:stretch;gap:0}.thinking .progress-log{margin:10px 0 0 22px}.retrieval-details summary::after{display:none}.retrieval-chevron{width:14px;height:14px;flex:none;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;transition:transform .15s}.retrieval-details:not([open]) .retrieval-chevron{transform:rotate(-90deg)}
</style>

<style>
.retrieval-details{display:block;margin:0 0 12px;padding:0;border:0;border-radius:0;background:transparent}.retrieval-details summary{display:inline-flex;justify-content:flex-start;gap:8px;padding:4px 0}.retrieval-details summary .retrieval-count{margin-left:0}.retrieval-details[open]{padding-bottom:12px;border-bottom:1px solid var(--line)}.retrieval-details .progress-log{max-width:520px;margin-top:7px}
</style>

<style>
.composer-context { display:flex; align-items:center; gap:8px; width:fit-content; max-width:100%; margin:0 0 12px; padding:3px 6px 3px 9px; border:1px solid var(--line); border-radius:8px; background:var(--side); color:var(--muted); font-size:12px; }
.composer-context-project { max-width:180px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; color:var(--text); }
.composer-context button { width:20px; height:20px; padding:0; border:0; border-radius:5px; background:transparent; color:var(--muted); cursor:pointer; font-size:16px; }
.composer-context button:hover { background:var(--hover); color:var(--text); }
.composer-context button:disabled { opacity:.5; cursor:not-allowed; }
.composer-context-divider { width:1px; height:16px; background:var(--line); flex:none; }
.composer-context select { max-width:145px; border:0; outline-color:var(--accent-ink); background:transparent; color:var(--text); font:inherit; cursor:pointer; }
.composer-context-mode { color:var(--text); white-space:nowrap; }
@media(max-width:700px) { .composer-hint { display:flex; } .composer-bottom { justify-content:space-between; gap:4px; } .composer-context-project { max-width:110px; } .composer-actions .model-trigger { max-width:min(180px, 34vw); padding:0 6px; gap:4px; } }
</style>

<style>
/* The mark is kept separate from the interface accent for a consistent identity. */
.sidebar-logo { display: inline-flex; align-items: center; gap: 9px; min-width: 0; letter-spacing: -.02em; }
.sidebar-logo img { display: block; width: 25px; height: 19px; object-fit: contain; flex: none; }
.welcome-symbol, .dark .welcome-symbol { background: #f2f3ff; box-shadow: 0 8px 22px #0719f31c; }
.welcome-symbol img { display: block; width: 36px; height: 27px; object-fit: contain; }
.dark .welcome-symbol { background: #e9ebff; }
.dark .sidebar-logo img, .dark .message-brand-mark { background: #e9ebff; border-radius: 4px; padding: 2px; }
.message-brand-mark { display: inline-block; width: 17px; height: 13px; margin-right: 7px; vertical-align: -1px; object-fit: contain; }
</style>
