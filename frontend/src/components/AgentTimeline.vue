<script setup lang="ts">
import { computed } from 'vue'
import type { AgentEvent } from '../services/agent'

const props = defineProps<{ events: AgentEvent[]; status: string }>()
const stages: Record<string, string> = { preparing: '读取索引', sparse: '关键词匹配', loading_embedding: '准备向量模型',
  embedding_wait: '等待模型加载', embedding_import: '导入模型依赖', embedding_device_check: '检查推理设备',
  embedding_load_model: '加载模型', embedding_cached: '复用已加载模型', embedding_cuda: '生成查询向量',
  embedding_cpu: '生成查询向量', matching: '匹配候选片段', ranking: '整理候选结果',
  loading_reranker: '准备重排模型', reranking_cpu: '重排序', reranking_cuda: '重排序', reranking: '重排序' }
const stageLabel = (stage?: string) => stage ? (stages[stage] || stage) : ''
const names: Record<string, string> = { list_files: '查看项目文件', read_file: '读取文件', search_code: '搜索代码', retrieve_knowledge: '检索知识库' }
const displayStatus = computed(() => props.status === 'running' && props.events[props.events.length - 1]?.type === 'model.started' ? '正在请求模型' : props.status || '尚未运行')
const items = computed(() => {
  const result: (AgentEvent & { stages?: AgentEvent[] })[] = []
  for (const event of props.events) {
    if (!['tool.started', 'tool.completed', 'retrieval.progress'].includes(event.type)) continue
    if (event.type === 'retrieval.progress') {
      const item = result.find(item => item.call_id === event.call_id && item.step === event.step)
      if (item) item.stages = [...(item.stages || []), event]
      continue
    }
    if (event.type === 'tool.completed') {
      const pos = result.findIndex(item => item.type === 'tool.started' && item.call_id === event.call_id && item.step === event.step)
      if (pos >= 0) { result[pos] = { ...result[pos], ...event }; continue }
    }
    result.push({ ...event })
  }
  return result
})
</script>

<template>
  <details class="agent-progress" aria-label="Agent 执行时间线">
    <summary>执行过程 <span>{{ displayStatus }}<template v-if="items.length"> · {{ items.length }} 步</template></span></summary>
    <ol class="timeline">
      <li v-for="(event, i) in items" :key="i">
        <div class="event-heading">
          <strong>{{ event.name ? (names[event.name] || event.name) : '工具' }}<template v-if="event.name"> · {{ event.name }}</template></strong>
          <span>步骤 {{ event.step ?? '—' }} · {{ event.status || '运行中' }}</span>
        </div>
        <div v-if="event.arguments && Object.keys(event.arguments).length">参数：{{ Object.entries(event.arguments).map(([k, v]) => k + ': ' + v).join(' · ') }}</div>
        <div v-if="event.duration_ms != null">耗时 {{ event.duration_ms }} ms</div>
        <div v-if="event.result_count != null && !event.actual_mode">返回 {{ event.result_count }} 条结果</div>
        <div v-if="event.actual_mode">检索 {{ event.requested_mode }} → {{ event.actual_mode }} · Rerank {{ event.actual_rerank ? 'on' : 'off' }} · Top {{ event.top_k }} · {{ event.result_count }} 条结果</div>
        <div v-if="event.selection_reason">{{ event.selection_reason }}</div>
        <div v-if="event.retrieval_latency_ms != null">召回 {{ event.retrieval_latency_ms }} ms · 重排 {{ event.rerank_latency_ms ?? 0 }} ms</div>
        <div v-if="event.stages?.length">当前阶段：{{ stageLabel(event.stages[event.stages.length - 1].stage) }}<template v-if="event.stages[event.stages.length - 1].total"> · {{ event.stages[event.stages.length - 1].done }}/{{ event.stages[event.stages.length - 1].total }}</template></div>
        <div v-if="event.error_code">错误：{{ event.error_code }}</div>
        <div v-if="event.fallback_reason">降级：{{ event.fallback_reason }}</div>
      </li>
    </ol>
  </details>
</template>

<style scoped>
.timeline { list-style: none; margin: 8px 0 0; padding: 0; display: grid; gap: 8px; }
.timeline li { border-left: 2px solid var(--accent, #99502e); padding: 4px 10px; font-size: 12px; overflow-wrap: anywhere; }
.event-heading { display: flex; gap: 10px; flex-wrap: wrap; }
.agent-progress { margin: 0 0 8px; padding: 8px 12px; border: 1px solid var(--line); border-radius: 12px; background: var(--box); color: var(--text); font-size: 12px; }
summary { cursor: pointer; font-weight: 600; }
summary span { color: var(--muted); font-weight: 400; }
.timeline { max-height: 180px; overflow-y: auto; }
</style>
