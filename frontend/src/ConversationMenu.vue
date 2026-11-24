<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
const props = defineProps<{ pinned?: boolean; disabled?: boolean; placement?: 'right' | 'bottom' }>()
const emit = defineEmits<{ rename: []; pin: []; delete: []; move: [] }>()
const open = ref(false)
const tipVisible = ref(false)
const palette = ref<Record<string, string>>({})
const tipPosition = ref({ left: 0, top: 0 })
function showTip() {
  if (open.value || !trigger.value) return
  const rect = trigger.value.getBoundingClientRect()
  const style = getComputedStyle(trigger.value)
  palette.value = Object.fromEntries(['--box', '--text', '--muted', '--line', '--hover', '--accent-ink'].map(key => [key, style.getPropertyValue(key)]))
  tipPosition.value = { left: Math.max(8, Math.min(rect.right - 72, window.innerWidth - 80)), top: props.placement === 'right' && rect.top >= 38 ? rect.top - 38 : Math.min(window.innerHeight - 36, rect.bottom + 6) }
  tipVisible.value = true
}
const trigger = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const position = ref({ top: 0, left: 0 })
function toggle() {
  if (open.value) { open.value = false; return }
  tipVisible.value = false
  const rect = trigger.value!.getBoundingClientRect()
  const style = getComputedStyle(trigger.value!)
  palette.value = Object.fromEntries(['--box', '--text', '--muted', '--line', '--hover', '--accent-ink'].map(key => [key, style.getPropertyValue(key)]))
  const width = 176
  const right = rect.right + 8
  const left = props.placement === 'right' && right + width <= window.innerWidth - 8 ? right : rect.right - width
  position.value = { left: Math.max(8, Math.min(left, window.innerWidth - width - 8)), top: Math.max(8, Math.min(props.placement === 'right' ? rect.top : rect.bottom + 6, window.innerHeight - 204)) }
  open.value = true
}
function outside(e: PointerEvent) { if (!trigger.value?.contains(e.target as Node) && !menu.value?.contains(e.target as Node)) open.value = false }
function keydown(e: KeyboardEvent) { if (e.key === 'Escape' && open.value) { open.value = false; trigger.value?.focus() } }
onMounted(() => { document.addEventListener('pointerdown', outside); document.addEventListener('keydown', keydown) })
onUnmounted(() => { document.removeEventListener('pointerdown', outside); document.removeEventListener('keydown', keydown) })
function action(name: 'rename' | 'pin' | 'delete' | 'move') { open.value = false; if (name === 'rename') emit('rename'); else if (name === 'pin') emit('pin'); else if (name === 'delete') emit('delete'); else emit('move') }
</script>
<template>
  <button ref="trigger" type="button" class="conversation-more" :disabled="disabled" aria-label="聊天操作" data-chat-tip="聊天操作" aria-haspopup="menu" :aria-expanded="open" @mouseenter="showTip" @mouseleave="tipVisible = false" @focus="showTip" @blur="tipVisible = false" @click="toggle">⋯</button>
  <Teleport to="body"><div v-if="tipVisible && !open" class="conversation-tooltip" :style="{ ...palette, left: tipPosition.left + 'px', top: tipPosition.top + 'px' }">聊天操作</div><div v-if="open" ref="menu" class="conversation-menu" role="menu" :style="{...palette, left: position.left + 'px', top: position.top + 'px'}"><button type="button" role="menuitem" @click="action('rename')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20l4-.8L19 8.2 15.8 5 4.8 16zM14.5 6.3l3.2 3.2"/></svg>重命名</button><button type="button" role="menuitem" @click="action('pin')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14 3 7 7-3 1-3 4v3l-2 1-3-3-5 5-1-1 5-5-3-3 1-2h3l4-3 1-3Z"/><path v-if="props.pinned" d="M3 3l18 18"/></svg>{{ props.pinned ? '取消置顶' : '置顶' }}</button><button type="button" role="menuitem" class="danger" @click="action('delete')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M9 6V4h6v2m3 0-1 13H7L6 6m4 4v5m4-5v5"/></svg>删除</button><button type="button" role="menuitem" class="move-item" @click="action('move')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/><path d="M8 13h8m-3-3 3 3-3 3"/></svg>移至项目</button></div></Teleport>
</template>
<style>
.conversation-more{display:inline-flex;align-items:center;justify-content:center;width:32px;height:32px;padding:0;border:0;border-radius:8px;background:transparent;color:var(--muted);font-size:22px;line-height:1;cursor:pointer}.conversation-more:hover,.conversation-more:focus-visible{background:var(--hover);color:var(--text)}.conversation-more:disabled{opacity:.45;cursor:not-allowed}.conversation-menu{position:fixed;z-index:1000;width:150px;padding:5px;border:1px solid var(--line);border-radius:10px;background:var(--box);box-shadow:0 8px 28px #0003}.conversation-menu button{display:block;width:100%;padding:9px 10px;border:0;border-radius:6px;background:transparent;color:var(--text);text-align:left;font-size:13px;cursor:pointer}.conversation-menu button:hover,.conversation-menu button:focus-visible{background:var(--hover)}.conversation-menu .danger{color:#d96b5f}
</style>

<style>
.conversation-more{position:relative}.conversation-more::after{content:attr(data-chat-tip);position:absolute;bottom:calc(100% + 7px);left:50%;transform:translateX(-50%);padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:var(--box);color:var(--text);font-size:11px;line-height:1.4;white-space:nowrap;box-shadow:0 4px 14px #0003;opacity:0;pointer-events:none}.conversation-more:hover::after,.conversation-more:focus-visible::after{opacity:1}.conversation-more:hover,.conversation-more[aria-expanded=true]{color:var(--accent-ink)}.conversation-menu{width:176px;padding:7px;border-radius:12px}.conversation-menu button{display:flex;align-items:center;gap:10px;padding:10px;border-radius:8px}.conversation-menu button svg{width:17px;height:17px;flex:none;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}.conversation-menu .danger{border-top:1px solid var(--line);margin-top:4px;padding-top:12px;border-radius:0 0 8px 8px}
</style>

<style>
.conversation-more::after{display:none!important}.conversation-tooltip{position:fixed;z-index:1001;padding:6px 9px;background:var(--box, #fff);color:var(--text, #222);border:1px solid var(--line, #ddd);border-radius:7px;box-shadow:0 4px 14px #0003;font-size:11px;white-space:nowrap;pointer-events:none}.conversation-more[aria-expanded=true]:hover{background:transparent}
</style>

<style>.conversation-menu .move-item{border-top:1px solid var(--line);margin-top:4px;padding-top:12px;border-radius:0 0 8px 8px}</style>
