<script setup lang="ts">
import { computed } from 'vue'
import type { AgentEvent } from '../services/agent'

const props = defineProps<{ events: AgentEvent[]; status: string }>()
const items = computed(() => {
  const result: AgentEvent[] = []
  for (const event of props.events) {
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
  <section class="agent-progress" aria-label="Agent 执行时间线">
    <strong>Agent 执行过程 · {{ status || '尚未运行' }}</strong>
    <ol class="timeline">
      <li v-for="(event, i) in items" :key="i">
        <div class="event-heading">
          <strong>{{ event.name || '工具' }}</strong>
          <span>步骤 {{ event.step ?? '—' }} · {{ event.status || '运行中' }}</span>
        </div>
        <div v-if="event.duration_ms != null">耗时 {{ event.duration_ms }} ms</div>
        <div v-if="event.actual_mode">检索 {{ event.actual_mode }} · Rerank {{ event.actual_rerank ? 'on' : 'off' }} · Top {{ event.top_k }} · {{ event.result_count }} 条结果</div>
        <div v-if="event.error_code">错误：{{ event.error_code }}</div>
        <div v-if="event.fallback_reason">降级：{{ event.fallback_reason }}</div>
      </li>
    </ol>
  </section>
</template>

<style scoped>
.timeline { list-style: none; margin: 8px 0 0; padding: 0; display: grid; gap: 8px; }
.timeline li { border-left: 2px solid var(--accent, #99502e); padding: 4px 10px; font-size: 12px; overflow-wrap: anywhere; }
.event-heading { display: flex; gap: 10px; flex-wrap: wrap; }
</style>
