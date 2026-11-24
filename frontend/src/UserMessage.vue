<script setup lang="ts">
import { ref, watch, onMounted, onBeforeUnmount, nextTick } from 'vue'
const props = defineProps<{ content: string }>()
const expanded = ref(false)
const overflows = ref(false)
const text = ref<HTMLElement | null>(null)
let observer: ResizeObserver | undefined
function measure() {
  const el = text.value
  if (!el) return
  overflows.value = el.scrollHeight > 320 + 1
}
watch(() => props.content, () => { expanded.value = false; nextTick(measure) })
onMounted(() => { observer = new ResizeObserver(measure); if (text.value) observer.observe(text.value); nextTick(measure) })
onBeforeUnmount(() => observer?.disconnect())
</script>
<template><div class="message-content user-message-content"><div ref="text" class="user-message-text" :class="{ collapsed: !expanded }">{{ content }}</div><button v-if="overflows" type="button" class="message-expand" :aria-expanded="expanded" @click="expanded = !expanded">{{ expanded ? '收起' : '展开全文' }} <svg viewBox="0 0 16 16" aria-hidden="true" :class="{ flipped: expanded }"><path d="m4 6 4 4 4-4"/></svg></button></div></template>
<style scoped>.user-message-text{white-space:pre-wrap;overflow-wrap:anywhere}.user-message-text.collapsed{max-height:320px;overflow:hidden}.message-expand{display:flex;align-items:center;gap:4px;margin-top:10px;padding:2px 0;border:0;background:transparent;color:inherit;font:inherit;font-size:12px;cursor:pointer}.message-expand:hover{text-decoration:underline}.message-expand svg{width:14px;height:14px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.message-expand svg.flipped{transform:rotate(180deg)}</style>
