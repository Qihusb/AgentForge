"""Inventory lookup for the evaluation fixture."""

def find_item(name, items):
    for item in items:
        if item['name'] == name:
            return item
    return None
