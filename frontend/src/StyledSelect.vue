<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
const props = defineProps<{ modelValue: string; options: { value: string; label: string }[]; label: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const open = ref(false)
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
function outside(event: PointerEvent) { if (!root.value?.contains(event.target as Node)) open.value = false }
function keydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && open.value) { open.value = false; trigger.value?.focus() }
  if (!open.value || !['ArrowDown', 'ArrowUp'].includes(event.key)) return
  event.preventDefault()
  const buttons = Array.from(root.value?.querySelectorAll<HTMLButtonElement>('[role=option]') || [])
  if (!buttons.length) return
  const index = buttons.indexOf(document.activeElement as HTMLButtonElement)
  buttons[index < 0 ? 0 : (index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length].focus()
}
function select(value: string) { emit('update:modelValue', value); open.value = false; trigger.value?.focus() }
onMounted(() => document.addEventListener('pointerdown', outside))
onUnmounted(() => document.removeEventListener('pointerdown', outside))
</script>
<template>
  <div ref="root" class="select" @keydown="keydown">
    <button ref="trigger" type="button" class="trigger" :aria-label="label" aria-haspopup="listbox" :aria-expanded="open" @click="open = !open">
      <span>{{ props.options.find(o => o.value === modelValue)?.label }}</span><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 6 4 4 4-4"/></svg>
    </button>
    <div v-if="open" class="menu" role="listbox" :aria-label="label">
      <button v-for="option in options" :key="option.value" type="button" role="option" :aria-selected="modelValue === option.value" @click="select(option.value)">{{ option.label }}<span v-if="modelValue === option.value">✓</span></button>
    </div>
  </div>
</template>
<style scoped>
.select{position:relative;display:inline-block;vertical-align:middle}.trigger{display:flex;gap:12px;align-items:center;justify-content:space-between;min-height:32px;padding:6px 10px;border:1px solid var(--line);border-radius:8px;background:var(--box);color:var(--text);font-size:12px;cursor:pointer}.trigger:hover,.trigger:focus-visible{background:var(--hover);border-color:var(--muted)}svg{width:14px;height:14px;fill:none;stroke:var(--muted);stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.menu{position:absolute;left:0;bottom:calc(100% + 6px);z-index:8;min-width:150px;padding:5px;border:1px solid var(--line);border-radius:10px;background:var(--box);box-shadow:0 10px 28px #0004}.menu button{display:flex;justify-content:space-between;gap:18px;width:100%;padding:9px 10px;border:0;border-radius:6px;background:transparent;color:var(--text);text-align:left;white-space:nowrap;font-size:12px;cursor:pointer}.menu button:hover,.menu button:focus-visible{background:var(--hover);outline:none}.menu button span{color:var(--accent-ink)}
</style>
