<script setup lang="ts">
import type { AgentEvent } from '../services/agent'
defineProps<{ events: AgentEvent[]; status: string }>()
</script>

<template>
  <div class="agent-progress">
    <strong>Agent 执行过程 · {{ status || '尚未运行' }}</strong>
    <div v-for="(event, i) in events" :key="i">
      {{ event.type }} {{ event.name }}
      <span v-if="event.step"> · 步骤 {{ event.step }}</span>
      <span v-if="event.request_id"> #{{ event.request_id }}</span>
      <span v-if="event.status"> · {{ event.status }}</span>
      <span v-if="event.duration_ms != null"> · {{ event.duration_ms }} ms</span>
      <span v-if="event.requested_mode"> · {{ event.requested_mode }} → {{ event.actual_mode }} · Rerank {{ event.actual_rerank ? 'on' : 'off' }} · Top {{ event.top_k }} · {{ event.result_count }} 条</span>
      <span v-if="event.error_code"> · {{ event.error_code }}</span>
      <span v-if="event.fallback_reason"> · {{ event.fallback_reason }}</span>
    </div>
  </div>
</template>
