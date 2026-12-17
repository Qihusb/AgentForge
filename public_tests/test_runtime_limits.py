import pytest
from backend.core.agent.runtime import ToolRegistry, run_agent


@pytest.mark.asyncio
async def test_max_steps_returns_limit_status():
    class Model:
        async def chat_with_tools(self, messages, *args):
            return {'message': {'role': 'assistant', 'tool_calls': [
                {'id': str(len(messages)), 'function': {'name': 'missing', 'arguments': '{}'}}]}}
    result = await run_agent(Model(), 'mock', 'task', ToolRegistry(), max_steps=2, max_repeats=10)
    assert result['status'] == 'limit_reached'
    assert result['reason'] == '模型轮数达到上限'
    assert sum(message['role'] == 'tool' for message in result['messages']) == 2
