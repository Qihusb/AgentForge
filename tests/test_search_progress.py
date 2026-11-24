import asyncio
import json

from backend.api import main
from backend.core.rag import semantic


def test_search_stream_reports_stages_and_result(monkeypatch):
    monkeypatch.setattr(main.projects, 'get_index', lambda _: {'files': {}})
    def fake_search(index, query, top_k, path, language, mode, rerank, report):
        report('reranking', 1, 2, 3.0)
        return [{'path': 'a.py'}]
    monkeypatch.setattr(main, 'search', fake_search)
    async def collect():
        response = await main.search_project_stream('p', main.SearchRequest(query='test'), None)
        return [chunk async for chunk in response.body_iterator]
    events = [json.loads(chunk[6:]) for chunk in asyncio.run(collect())]
    assert [event['type'] for event in events] == ['progress', 'progress', 'result']
    assert events[1]['done'] == 1 and events[-1]['sources'][0]['path'] == 'a.py'


def test_rerank_progress_reports_each_item(monkeypatch):
    class Scores:
        def tolist(self): return [0.5]
    class Model:
        def predict(self, pairs, **kwargs):
            assert len(pairs) == 1
            return Scores()
    monkeypatch.setattr(semantic, 'model_path', lambda _: 'fake')
    monkeypatch.setattr(semantic, 'reranker_model', lambda _: Model())
    events = []
    assert semantic.rerank_progress('q', ['a', 'b'], lambda *args: events.append(args)) == [0.5, 0.5]
    assert [(event[1], event[2]) for event in events[1:]] == [(0, 2), (1, 2), (2, 2)]
