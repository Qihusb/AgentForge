<script setup lang="ts">
import { computed, ref } from 'vue'
interface Node { name: string; path: string; children: Node[]; file: boolean }
const props = withDefaults(defineProps<{ files: string[]; prefix?: string; selected?: string; indexed?: string[] }>(), { prefix: '' })
const opened = ref<Record<string, boolean>>({})
const indexedSet = computed(() => new Set(props.indexed || []))
const emit = defineEmits<{ select: [path: string] }>()
const tree = computed(() => {
  const names = new Map<string, Node>()
  for (const item of props.files) { const [name, ...rest] = item.split('/'); if (!name) continue; if (!names.has(name)) names.set(name, { name, path: props.prefix + name, children: [], file: rest.length === 0 }) }
  return [...names.values()].sort((a,b) => Number(a.file) - Number(b.file) || a.name.localeCompare(b.name))
})
</script>
<template><ul class="tree"><li v-for="node in tree" :key="node.path"><details v-if="!node.file" @toggle="opened[node.path] = ($event.target as HTMLDetailsElement).open"><summary><span aria-hidden="true">▸</span> {{ node.name }}</summary><FileTree v-if="opened[node.path]" :files="files.filter(p => p.startsWith(node.name + '/')).map(p => p.slice(node.name.length + 1))" :prefix="node.path + '/'" :selected="selected" :indexed="indexed" @select="emit('select', $event)" /></details><button v-else type="button" :class="{selected: selected === node.path}" :title="node.path" @click="emit('select', node.path)"><span aria-hidden="true">▤</span> {{ node.name }}<small v-if="indexedSet.has(node.path)" class="indexed-badge">已索引</small></button></li></ul></template>
<style scoped>.tree{list-style:none;padding:0 0 0 12px;margin:0}.tree summary,.tree button{display:block;width:100%;padding:5px 7px;border:0;border-radius:6px;background:transparent;color:var(--text);text-align:left;font:inherit;cursor:pointer;overflow-wrap:anywhere}.tree summary{list-style:none}.tree summary::-webkit-details-marker{display:none}.tree details[open]>summary span{display:inline-block;transform:rotate(90deg)}.tree button:hover,.tree summary:hover,.tree button.selected{background:var(--hover)}.tree button span,.tree summary span{color:var(--muted)}</style>

<style scoped>.indexed-badge{float:right;margin-left:8px;font-size:10px;color:var(--muted);font-weight:400}</style>
