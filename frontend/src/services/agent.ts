export type AgentEvent = {
  type: string; name?: string; call_id?: string; request_id?: string; step?: number; duration_ms?: number
  status?: string; error_code?: string; requested_mode?: string; actual_mode?: string
  actual_rerank?: boolean; top_k?: number; fallback_reason?: string | null; result_count?: number | null
  selection_reason?: string | null
  retrieval_latency_ms?: number | null; rerank_latency_ms?: number | null
  stage?: string; done?: number; total?: number; eta?: number | null
  arguments?: Record<string, string>
}

type HistoryMessage = { role: 'user' | 'assistant'; content: string; interrupted?: boolean }
type Retrieval = { mode: string; top_k: number; rerank: boolean; path: string; language: string; allow_fallback: boolean }
export type AgentSource = { path: string; start_line: number; end_line: number; text: string; score?: number }
export type AgentResult = { id: string; answer?: string; reason?: string; status: string; events: AgentEvent[]; sources?: AgentSource[] }

export function recentAgentHistory(messages: HistoryMessage[]): HistoryMessage[] {
  const result: HistoryMessage[] = []
  let budget = 24000
  for (const message of [...messages].reverse()) {
    if (message.interrupted || !message.content.trim()) continue
    if (result.length >= 20 || message.content.length > 10000 || message.content.length > budget) break
    result.unshift({ role: message.role, content: message.content })
    budget -= message.content.length
  }
  return result
}

export async function runReadOnlyAgent(
  input: { project_id: string; task: string; model: string | null; retrieval: Retrieval; history: HistoryMessage[]; options?: { temperature: number; max_tokens: number; max_steps: number; max_tool_calls: number } },
  signal: AbortSignal,
  onUpdate: (events: AgentEvent[], status: string) => void,
): Promise<AgentResult> {
  const created = await fetch('/api/agent/read-only/runs', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input),
  })
  if (!created.ok) throw new Error('无法启动 Agent 任务')
  const run = await created.json()
  while (true) {
    if (signal.aborted) {
      await fetch(`/api/agent/read-only/runs/${run.id}/cancel`, { method: 'POST' })
      throw new DOMException('已取消', 'AbortError')
    }
    let response: Response
    try {
      response = await fetch(`/api/agent/read-only/runs/${run.id}`, { signal })
    } catch (error) {
      if (signal.aborted) {
        await fetch(`/api/agent/read-only/runs/${run.id}/cancel`, { method: 'POST' })
        throw new DOMException('已取消', 'AbortError')
      }
      throw error
    }
    if (!response.ok) throw new Error('无法获取 Agent 任务状态')
    const state = await response.json()
    if (signal.aborted) {
      await fetch(`/api/agent/read-only/runs/${run.id}/cancel`, { method: 'POST' })
      throw new DOMException('已取消', 'AbortError')
    }
    onUpdate(state.events || [], state.status)
    if (state.status !== 'running') return state
    await new Promise(resolve => setTimeout(resolve, 700))
  }
}
