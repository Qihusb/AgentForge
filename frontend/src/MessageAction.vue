<script setup lang="ts">
import { ref, nextTick } from 'vue'
const emit = defineEmits<{ click: [] }>()
const props = defineProps<{ label: string; disabled?: boolean }>()
const visible = ref(false), anchor = ref<HTMLButtonElement | null>(null), tip = ref<HTMLElement | null>(null)
const pos = ref({left: 0, top: 0}), palette = ref<Record<string,string>>({})
async function show() {
  if (!anchor.value || props.disabled) return
  const style = getComputedStyle(anchor.value)
  palette.value = Object.fromEntries(['--box','--text','--line'].map(key => [key, style.getPropertyValue(key)]))
  visible.value = true
  await nextTick()
  if (!anchor.value || !tip.value || !visible.value) return
  const rect = anchor.value.getBoundingClientRect(), size = tip.value.getBoundingClientRect()
  pos.value = { left: Math.max(8, Math.min(rect.left + rect.width / 2 - size.width / 2, window.innerWidth - size.width - 8)), top: rect.top >= size.height + 6 ? rect.top - size.height - 6 : rect.bottom + 6 }
}
</script>
<template><button ref="anchor" type="button" :disabled="disabled" :aria-label="label" @mouseenter="show" @mouseleave="visible = false" @focus="show" @blur="visible = false" @click="visible = false; emit('click')"><slot /></button><Teleport to="body"><div v-if="visible && !disabled" ref="tip" class="conversation-tooltip" :style="{...palette,left:pos.left+'px',top:pos.top+'px'}" role="tooltip">{{ label }}</div></Teleport></template>
