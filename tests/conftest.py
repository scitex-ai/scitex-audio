"""Pytest fixtures and rootdir marker for this package.

An empty conftest.py at tests/ is the canonical SciTeX
convention (audit-project PS208) — it pins the pytest
rootdir and gives downstream fixtures a home.

Coverage of child Python processes is set in pyproject.toml (coverage's own
``patch = ["subprocess"]``). Nothing here writes into site-packages or changes
the COVERAGE_* variables.
"""
