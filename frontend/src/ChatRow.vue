<script setup lang="ts">
import { nextTick, ref } from 'vue'
import ConversationMenu from './ConversationMenu.vue'
defineProps<{ chat: { id: string; title: string; pinned?: boolean }; selected: boolean; loading: boolean; projectName?: string }>()
const emit = defineEmits<{ select: []; pin: []; delete: []; rename: []; move: [] }>()
const row = ref<HTMLElement | null>(null)
const hover = ref(false)
const pinTip = ref(false)
const pinPosition = ref({ left: 0, top: 0 })
const pinPalette = ref<Record<string, string>>({})
function showPinTip(event: Event) {
  const target = event.currentTarget as HTMLElement
  const rect = target.getBoundingClientRect()
  const style = getComputedStyle(target)
  pinPalette.value = Object.fromEntries(['--box', '--text', '--line'].map(key => [key, style.getPropertyValue(key)]))
  pinPosition.value = { left: Math.max(8, Math.min(rect.right - 72, window.innerWidth - 80)), top: rect.top >= 38 ? rect.top - 38 : rect.bottom + 6 }
  pinTip.value = true
}
const cardPosition = ref({ left: 0, top: 0 })
const cardPalette = ref<Record<string, string>>({})
function showPreview() {
  hover.value = true
  nextTick(() => {
    if (!row.value || !hover.value) return
    const rect = row.value.getBoundingClientRect()
    const style = getComputedStyle(row.value)
    cardPalette.value = Object.fromEntries(['--box', '--text', '--muted', '--line'].map(key => [key, style.getPropertyValue(key)]))
    cardPosition.value = { left: Math.max(8, Math.min(rect.right + 8, window.innerWidth - 300)), top: Math.max(8, Math.min(rect.top, window.innerHeight - 100)) }
  })
}
</script>
<template>
  <div ref="row" class="chat-row" :class="{ selected }" @mouseenter="showPreview" @mouseleave="hover = false">
    <button class="chat-title" :disabled="loading" @click="emit('select')"><span class="title-box">{{ chat.title }}</span></button>
    <div class="chat-actions" @mouseenter="hover = false" @mouseleave="showPreview">
      <button :disabled="loading" @mouseenter="showPinTip" @mouseleave="pinTip = false" @focus="showPinTip" @blur="pinTip = false" :aria-label="chat.pinned ? '取消置顶' : '置顶会话'" @click="emit('pin')"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 3 7 7-3 1-3 4v3l-2 1-3-3-5 5-1-1 5-5-3-3 1-2h3l4-3 1-3Z"/><path v-if="chat.pinned" d="M3 3l18 18"/></svg></button>
      <ConversationMenu placement="right" :disabled="loading" :pinned="chat.pinned" @rename="emit('rename')" @pin="emit('pin')" @delete="emit('delete')" @move="emit('move')" />
    </div>
    <Teleport to="body"><div v-if="pinTip" class="conversation-tooltip" :style="{ ...pinPalette, left: pinPosition.left + 'px', top: pinPosition.top + 'px' }">{{ chat.pinned ? '取消置顶' : '置顶会话' }}</div></Teleport>
    <Teleport to="body"><div v-if="hover && projectName" class="conversation-preview" :style="{ ...cardPalette, left: cardPosition.left + 'px', top: cardPosition.top + 'px' }" aria-hidden="true"><strong>{{ chat.title }}</strong><span><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/></svg>{{ projectName }}</span></div></Teleport>
  </div>
</template>
<style scoped>
.chat-row{position:relative;display:flex;align-items:center;min-width:0;isolation:isolate}.chat-row::before{content:"";position:absolute;inset:1px 0;border-radius:9px;z-index:-1;pointer-events:none}.chat-row:hover::before,.chat-row.selected::before{background:var(--hover)}.chat-title{flex:1;min-width:0;padding:9px 14px;overflow:hidden;white-space:nowrap;text-align:left;border:0;background:none;color:var(--text);font-size:14px;cursor:pointer}.title-box{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.chat-actions{display:flex;opacity:0;transition:opacity .15s}.chat-row:hover .chat-actions,.chat-row:focus-within .chat-actions{opacity:1}.chat-actions button{position:relative;border:0;background:none;color:var(--muted);width:31px;height:34px;padding:8px 7px;font-size:17px;cursor:pointer}.chat-actions svg{width:17px;height:17px;display:block}.chat-actions button:hover{color:var(--accent-ink)}button:disabled{opacity:.45;cursor:not-allowed}.chat-actions button[data-tooltip]::after{content:attr(data-tooltip);position:absolute;right:0;bottom:calc(100% + 4px);z-index:5;padding:5px 8px;background:var(--box);color:var(--text);border:1px solid var(--line);border-radius:7px;box-shadow:0 5px 16px #0003;font-size:11px;white-space:nowrap;opacity:0;pointer-events:none}.chat-actions button[data-tooltip]:hover::after,.chat-actions button[data-tooltip]:focus-visible::after{opacity:1}.conversation-preview{position:fixed;z-index:3000;box-sizing:border-box;width:280px;max-width:calc(100vw - 16px);padding:12px 14px;border:1px solid var(--line);border-radius:12px;background:var(--box, #fff);color:var(--text);box-shadow:0 8px 28px #0004;pointer-events:none;font-size:13px}.conversation-preview strong{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.conversation-preview span{display:flex;gap:8px;align-items:center;margin-top:9px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.conversation-preview svg{width:16px;height:16px;flex:none}
</style>
