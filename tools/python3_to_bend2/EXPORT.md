# Py2Bend export boundary

The repository exporter produces four sibling archives: main, game, nanojev,
and py2bend. Compiler files retain their repository-relative paths.

Py2Bend owns `tools/python3_to_bend2/`, `tests/test_python3_to_bend2*.py`,
`tests/fixtures/python3_to_bend2/`, and the SEH lifetime certification driver
and its test. The Python package marker, project metadata, requirements and
root pytest configuration are shared with main. SEH and Stable Hub service
sources and their proof specifications remain in main.

Run compiler-only tests from the extracted root, for example:
`python -m pytest tests/test_python3_to_bend2_cli.py`. Service-specific tests
require overlaying the matching main archive into the same extraction parent.
Use the same timestamp exports for a coherent combined snapshot. The existing
installer rehome mode merges all four archives. Follow mode independently
rebuilds compiler archives for compiler-owned changes and rebuilds both main
and py2bend for shared metadata changes.
