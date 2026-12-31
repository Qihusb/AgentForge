import pytest
from pydantic import BaseModel
from backend.core.agent.context import trim_context
from backend.core.agent.runtime import Tool, ToolRegistry, run_agent


def test_context_trims_old_turns_without_splitting_tool_exchange():
    current = [{'role': 'user', 'content': 'current'},
               {'role': 'assistant', 'tool_calls': [{'id': 'x'}]},
               {'role': 'tool', 'tool_call_id': 'x', 'content': 'result'}]
    messages = [{'role': 'system', 'content': 'constraints'},
                {'role': 'user', 'content': 'old' * 500},
                {'role': 'assistant', 'content': 'old answer'}] + current
    assert trim_context(messages, 300) == [messages[0]] + current
    assert trim_context(messages, 20) is None


@pytest.mark.asyncio
async def test_unchanged_alternating_calls_stop():
    class Args(BaseModel):
        pass
    async def tool(_):
        return {'value': 1}
    registry = ToolRegistry()
    for name in ('a', 'b'):
        registry.register(Tool(name, name, Args, tool))
    class Model:
        def __init__(self): self.count = 0
        async def chat_with_tools(self, messages, *args):
            name = ('a', 'b')[self.count % 2]
            self.count += 1
            return {'message': {'role': 'assistant', 'tool_calls': [{'id': str(self.count), 'function': {'name': name, 'arguments': '{}'}}]}}
    model = Model()
    result = await run_agent(model, 'mock', 'task', registry, max_steps=10)
    assert result['status'] == 'limit_reached'
    assert model.count == 6
    assert result['messages'][-1]['tool_call_id'] == '6'


@pytest.mark.asyncio
async def test_execution_rechecks_read_only_permission():
    class Args(BaseModel):
        pass
    async def write(_):
        raise AssertionError('unauthorized tool must not execute')
    registry = ToolRegistry()
    registry.tools['write'] = Tool('write', 'write', Args, write, permission_level='WRITE')
    result = await registry.invoke('write', '{}', 1)
    assert result['code'] == 'permission_denied'
