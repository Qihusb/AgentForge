"""Bound model input while preserving complete tool exchanges."""
import json


def trim_context(messages: list[dict], max_chars: int = 120000) -> list[dict] | None:
    """Keep system/current task and latest complete turns; None means mandatory input exceeds budget.

    Character count is a conservative size bound, not a token count. Never split an
    assistant tool-call message from its matching tool results.
    """
    if not messages:
        return []
    system = [messages[0]] if messages[0].get('role') == 'system' else []
    offset = len(system)
    task_index = next((i for i in range(len(messages) - 1, offset - 1, -1)
                       if messages[i].get('role') == 'user'), None)
    if task_index is None:
        return None
    prefix = messages[offset:task_index]
    current = messages[task_index:]
    def size(items):
        return len(json.dumps(items, ensure_ascii=False))
    # The current task and its tool exchanges remain intact. If they alone exceed
    # the budget, stop rather than send malformed or partially paired messages.
    if size(system + current) > max_chars:
        return None
    while prefix and size(system + prefix + current) > max_chars:
        prefix = prefix[1:]
        while prefix and prefix[0].get('role') not in ('user',):
            prefix = prefix[1:]
    return system + prefix + current
