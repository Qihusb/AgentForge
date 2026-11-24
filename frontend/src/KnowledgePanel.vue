<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import FileTree from './FileTree.vue'
export type Project = { id: string; name: string; status: string; updated: string | null; error: string | null; processed?: number; total?: number; current_file?: string; phase?: string; vector_status?: string; vector_error?: string; files?: string[] }
const props = defineProps<{ project: Project | null; source: { path: string; start_line: number; end_line: number; text: string } | null; wrapPreview: boolean; previewFontSize: number }>()
const emit = defineEmits<{ close: []; refresh: []; update: [] }>()
const treeOpen = ref(true)
const detail = ref<Project | null>(null)
const projectFiles = ref<{ path: string; indexed: boolean }[]>([])
const listError = ref('')
const indexedPaths = computed(() => projectFiles.value.filter(item => item.indexed).map(item => item.path))
const query = ref('')
const selected = ref('')
const content = ref('')
const visibleLines = ref(300)
const lines = computed(() => content.value.split('\n'))
const shownLines = computed(() => lines.value.slice(0, visibleLines.value))
watch(content, () => { visibleLines.value = 300 })
const truncated = ref(false)
const error = ref('')
const loading = ref(false)
const citation = ref(false)
let requestVersion = 0
const files = computed(() => projectFiles.value.map(item => item.path).filter(path => path.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())))
let detailRequest = 0
watch([() => props.project?.id, () => props.project?.updated], async ([id]) => {
  const request = ++detailRequest
  if (!id) { detail.value = null; projectFiles.value = []; return }
  // 切换项目时先清空旧文件；相同项目完成更新前保留原列表。
  if (detail.value?.id !== id) { detail.value = null; projectFiles.value = [] }
  try {
    const response = await fetch(`/api/projects/${encodeURIComponent(id)}/files`)
    const data = await response.json()
    if (request === detailRequest && props.project?.id === id) { if (!response.ok) throw new Error(data.detail || '无法加载项目文件'); projectFiles.value = data.files; detail.value = { ...props.project!, files: data.files.filter((item: { indexed: boolean }) => item.indexed).map((item: { path: string }) => item.path) }; listError.value = '' }
  } catch { if (request === detailRequest) listError.value = '无法加载项目文件，请稍后重试。' }
}, { immediate: true })
watch(() => props.project?.id, () => { requestVersion++; selected.value = ''; content.value = ''; error.value = ''; citation.value = false; query.value = '' })
watch(() => props.source, source => { if (!source) return; requestVersion++; selected.value = source.path; content.value = source.text; citation.value = true; truncated.value = false; error.value = ''; loading.value = false })
async function openFile(path: string) {
  if (!props.project) return
  const version = ++requestVersion
  selected.value = path; loading.value = true; error.value = ''; citation.value = false; content.value = ''
  try {
    const r = await fetch(`/api/projects/${props.project.id}/file?path=${encodeURIComponent(path)}`)
    const data = await r.json()
    if (version !== requestVersion) return
    if (!r.ok) throw new Error(data.detail || '无法读取文件')
    content.value = data.content; truncated.value = data.truncated
  } catch (e) { if (version === requestVersion) error.value = e instanceof Error ? e.message : '无法读取文件' }
  finally { if (version === requestVersion) loading.value = false }
}
</script>
<template>
  <aside class="knowledge-panel">
    <header><strong>项目知识库</strong><button class="close" @click="emit('close')" aria-label="关闭知识库">×</button></header>
    <template v-if="project">
      <div class="knowledge-card overview"><div class="overview-head"><strong>{{ project.name }}</strong><span class="status">{{ project.status === 'ready' ? '已就绪' : project.status === 'indexing' ? '正在构建' : project.status === 'failed' ? '构建失败' : '等待构建' }}</span></div><p>{{ detail?.files?.length || 0 }} 个已索引文件<span v-if="project.updated"> · 更新于 {{ new Date(project.updated).toLocaleString() }}</span></p><p v-if="project.status === 'indexing'">{{ project.phase === 'embedding' ? '向量化' : '扫描文件' }} {{ project.processed || 0 }} / {{ project.total ?? '计算中' }} <span v-if="project.current_file">· {{ project.current_file }}</span></p><p v-if="project.status === 'ready'">向量索引：{{ project.vector_status === 'ready' ? '已就绪' : '不可用，请更新索引' }}</p><p v-if="project.vector_error" class="kb-error">{{ project.vector_error }}</p><p v-if="project.error" class="kb-error">{{ project.error }}</p><button :disabled="project.status === 'indexing'" @click="emit('update')">更新索引</button></div>
      <div v-if="selected" class="knowledge-card preview"><div class="preview-heading"><div><strong>{{ citation ? '引用片段' : '文件预览' }}</strong><p :title="selected">{{ selected }}</p></div><button class="close" aria-label="关闭预览" @click="selected = ''; requestVersion++">×</button></div><div class="preview-meta"><span>{{ citation && source ? `${source.start_line}–${source.end_line} 行` : '文本内容' }}</span><button v-if="citation" @click="openFile(selected)">查看完整文件</button></div><p v-if="loading">正在加载…</p><p v-else-if="error" class="kb-error">{{ error }}</p><div v-else class="source-code" :class="{wrap: wrapPreview}" :style="{fontSize: previewFontSize + 'px'}"><div v-for="(line, i) in shownLines" :key="i" class="source-line"><span class="line-number">{{ (citation && source ? source.start_line : 1) + i }}</span><code>{{ line || ' ' }}</code></div></div><button v-if="visibleLines < lines.length" type="button" class="load-lines" @click="visibleLines += 300">显示更多（{{ Math.min(visibleLines, lines.length) }} / {{ lines.length }} 行）</button><p v-if="truncated">文件较大，仅显示前 512 KB。</p></div>
      <div class="knowledge-card files-card"><button class="tree-toggle" :aria-expanded="treeOpen" @click="treeOpen = !treeOpen"><span>{{ treeOpen ? '▾' : '▸' }}</span> 项目文件 <small>{{ projectFiles.length }}</small></button><template v-if="treeOpen"><input v-model="query" class="file-search" placeholder="筛选文件路径…" aria-label="筛选项目文件"><FileTree :files="files" :selected="selected" :indexed="indexedPaths" @select="openFile" /><p v-if="!files.length">{{ listError || (query ? '没有匹配的文件' : '暂无项目文件') }}</p><p class="file-note">显示项目文件；标记的文件已纳入检索。排除依赖、构建目录及符号链接。</p></template></div>
    </template>
  </aside>
</template>
<style scoped>
.knowledge-panel{width:300px;flex:none;overflow:auto;border-left:1px solid var(--line);background:var(--side);padding:14px;color:var(--text)}header{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}button{background:var(--box);color:var(--text);border:1px solid var(--line);border-radius:7px;padding:6px 10px;cursor:pointer}.close{font-size:20px;border:0;background:transparent;padding:0 4px;color:var(--muted)}.knowledge-card{border:1px solid var(--line);border-radius:12px;background:var(--box);padding:14px;margin-bottom:12px;font-size:12px;overflow-wrap:anywhere}.knowledge-card p{color:var(--muted);margin:8px 0;line-height:1.5}.knowledge-card .kb-error{color:#db7777}.overview-head,.preview-heading,.preview-meta{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}.overview-head strong{min-width:0}.status{color:var(--accent-ink);white-space:nowrap}.preview-heading>div{min-width:0}.preview-heading p{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.preview-meta{align-items:center;color:var(--muted);margin:8px 0}.preview-meta button{padding:4px 7px;font-size:11px}.source-code{overflow:auto;max-height:360px;border:1px solid var(--line);border-radius:8px;background:var(--side);padding:8px 0;font-family:monospace;line-height:1.65}.source-line{display:flex;min-width:max-content}.line-number{width:42px;flex:none;padding:0 8px;text-align:right;color:var(--muted);user-select:none}.source-line code{padding-right:12px;white-space:pre;font:inherit}.source-code.wrap .source-line{min-width:0}.source-code.wrap code{white-space:pre-wrap;overflow-wrap:anywhere;min-width:0}.tree-toggle{display:flex;align-items:center;gap:6px;width:100%;border:0;padding:0;background:transparent;font-weight:700;text-align:left}.tree-toggle small{margin-left:auto;color:var(--muted)}.file-search{width:100%;box-sizing:border-box;margin:12px 0 6px;padding:7px 9px;border:1px solid var(--line);border-radius:7px;background:var(--side);color:var(--text)}.file-note{font-size:11px}@media(max-width:900px){.knowledge-panel{position:absolute;right:0;top:0;bottom:0;z-index:5;width:min(300px,90vw);box-shadow:0 0 30px #0004}}
</style>

<style scoped>.load-lines{margin-top:8px;font-size:11px}</style>
