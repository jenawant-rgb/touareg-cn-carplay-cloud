# Legacy import-only tools (archived)

These files were part of the early cloud bring-up, before the independent
CloudTouareg collectors existed in the new product. They are kept only for
provenance and are **not** part of the API, build, test suite, installer or
runtime chain.

- `relay.py`: a trusted-computer relay that read the old project's local
  `/api/car/snapshot` endpoint through the old local console; it is not used by
  the standalone collector/agent path.
- `import_snapshot.py` and `shortcuts/`: an iPhone shortcut snapshot-export
  workaround for the same old local endpoint.
- `test_import_snapshot.py` and `test_snapshot_check.py`: the old tests for
  those tools; their imports and relative paths assume the archived layout.
- `test_deployment.py` and the current API tests no longer import these files.

The service's `/api/snapshots`, `/api/snapshot` and collection-failure behavior
remains tested directly through the API. The frozen branch
`legacy/upstream-full` retains the complete original history.
