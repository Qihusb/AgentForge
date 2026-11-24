<script setup lang="ts">
import { nextTick, ref } from 'vue'
const props = defineProps<{ text: string }>()
const anchor = ref<HTMLElement | null>(null)
const bubble = ref<HTMLElement | null>(null)
const visible = ref(false)
const pos = ref({ left: 8, top: 8 })
const palette = ref<Record<string, string>>({})
async function show() {
  if (!anchor.value) return
  const style = getComputedStyle(anchor.value)
  palette.value = Object.fromEntries(['--box', '--text', '--line'].map(key => [key, style.getPropertyValue(key)]))
  visible.value = true
  await nextTick()
  if (!anchor.value || !bubble.value || !visible.value) return
  const rect = anchor.value.getBoundingClientRect(), tip = bubble.value.getBoundingClientRect()
  pos.value = { left: Math.max(8, Math.min(rect.left + rect.width / 2 - tip.width / 2, window.innerWidth - tip.width - 8)), top: rect.top >= tip.height + 8 ? rect.top - tip.height - 8 : Math.min(window.innerHeight - tip.height - 8, rect.bottom + 8) }
}
</script>
<template><span ref="anchor" class="help-tip" tabindex="0" role="img" :aria-label="props.text" @mouseenter="show" @mouseleave="visible = false" @focus="show" @blur="visible = false">?</span><Teleport to="body"><div v-if="visible" ref="bubble" class="help-tooltip" :style="{...palette, left: pos.left + 'px', top: pos.top + 'px'}" role="tooltip">{{ text }}</div></Teleport></template>
<style>.help-tooltip{position:fixed;z-index:10000;box-sizing:border-box;width:max-content;max-width:min(240px,calc(100vw - 16px));padding:9px 11px;border:1px solid var(--line,#ddd);border-radius:8px;background:var(--box,#fff);color:var(--text,#222);box-shadow:0 8px 24px #0004;font-size:12px;font-weight:400;line-height:1.5;white-space:normal;overflow-wrap:anywhere;opacity:1;pointer-events:none}</style>
