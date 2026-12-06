"""Historical simulation components. No exchange order execution is included.

The legacy float-based engine is intentionally not exported from the package
root. It remains importable by its explicit module path only for compatibility
tests; canonical research execution uses the Decimal lifecycle.
"""

__all__: list[str] = []
