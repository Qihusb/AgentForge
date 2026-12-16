import pytest
from pydantic import BaseModel, ConfigDict
from backend.core.agent.runtime import Tool, ToolRegistry, run_agent


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    query: str


@pytest.mark.asyncio
async def test_loop_feeds_tool_result_to_model():
    seen = []
    async def search(args):
        seen.append(args.query)
        return {"path": "a.py"}
    registry = ToolRegistry()
    registry.register(Tool("search", "search", Args, search))
    class Model:
        async def chat_with_tools(self, messages, model, tools, options, request_id):
            if len(messages) == 1:
                return {"message": {"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": {"name": "search", "arguments": '{"query":"x"}'}}]}}
            assert messages[-1]["tool_call_id"] == "1"
            return {"message": {"role": "assistant", "content": "找到"}}
    result = await run_agent(Model(), "model", "查找", registry)
    assert result["status"] == "completed"
    assert seen == ["x"]


@pytest.mark.asyncio
async def test_invalid_arguments_do_not_execute():
    async def fail(args):
        pytest.fail("should not execute")
    registry = ToolRegistry()
    registry.register(Tool("search", "search", Args, fail))
    result = await registry.invoke("search", '{"query": 1}', 1)
    assert result["code"] == "invalid_arguments"

@pytest.mark.asyncio
async def test_read_only_tools_confine_paths(tmp_path, monkeypatch):
    from backend.core.agent.read_tools import read_only_registry
    from backend.core.rag import projects
    root = tmp_path / 'workspace'
    root.mkdir()
    (root / 'code.py').write_text('def calculate_total():\n    return 0\n', encoding='utf-8')
    (tmp_path / 'outside.txt').write_text('private', encoding='utf-8')
    monkeypatch.setattr(projects, 'get_project_root', lambda _: str(root))
    monkeypatch.setattr(projects, 'list_project_files', lambda _: [{'path': 'code.py', 'indexed': False}])
    registry = read_only_registry('test')
    assert (await registry.invoke('read_file', '{"path":"../outside.txt"}', 2))['status'] == 'error'
    found = await registry.invoke('search_code', '{"query":"calculate_total"}', 2)
    assert found['data']['matches'][0]['path'] == 'code.py'

@pytest.mark.asyncio
async def test_read_only_run_lifecycle(monkeypatch):
    import asyncio
    from backend.core.agent import service
    registry = ToolRegistry()
    monkeypatch.setattr(service, 'read_only_registry', lambda _: registry)
    monkeypatch.setattr(service, 'save', lambda _: None)
    class Model:
        async def chat_with_tools(self, messages, model, tools, options, request_id):
            return {'message': {'role': 'assistant', 'content': '完成'}}
    state = await service.start('project', '检查', Model(), 'model')
    for _ in range(100):
        if state['status'] != 'running': break
        await asyncio.sleep(.001)
    await service.tasks[state['id']] if state['id'] in service.tasks else asyncio.sleep(0)
    assert state['status'] == 'completed'
    assert state['answer'] == '完成'

@pytest.mark.asyncio
async def test_equivalent_arguments_count_as_repeated_calls():
    async def search(args): return {'ok': True}
    registry = ToolRegistry()
    registry.register(Tool('search', 'search', Args, search))
    class Model:
        count = 0
        async def chat_with_tools(self, messages, model, tools, options, request_id):
            self.count += 1
            args = '{"query":"x"}' if self.count % 2 else '{ "query" : "x" }'
            return {'message': {'role': 'assistant', 'content': None, 'tool_calls': [{'id': str(self.count), 'type': 'function', 'function': {'name': 'search', 'arguments': args}}]}}
    result = await run_agent(Model(), 'model', 'search', registry, max_repeats=2)
    assert result['status'] == 'limit_reached'
    assert result['reason'] == '重复工具调用达到上限'

@pytest.mark.asyncio
async def test_cancel_immediately_records_cancelled(monkeypatch):
    import asyncio
    from backend.core.agent import service
    monkeypatch.setattr(service, 'read_only_registry', lambda _: ToolRegistry())
    saved = []
    monkeypatch.setattr(service, 'save', lambda state: saved.append(state.copy()))
    class Model:
        async def chat_with_tools(self, *args):
            await asyncio.sleep(100)
    state = await service.start('project', 'test', Model(), 'model')
    assert service.cancel(state['id'])
    for _ in range(100):
        if state['status'] == 'cancelled': break
        await asyncio.sleep(.001)
    assert state['status'] == 'cancelled'
    assert saved[-1]['status'] == 'cancelled'
