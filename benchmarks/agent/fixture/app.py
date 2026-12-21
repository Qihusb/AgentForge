"""A tiny example project used only for Agent evaluation."""
from inventory import find_item

def calculate_total(items):
    """Return the total price of all items."""
    return sum(item['price'] for item in items)

def checkout(name, items):
    """Look up an item and compute a total."""
    return find_item(name, items), calculate_total(items)
