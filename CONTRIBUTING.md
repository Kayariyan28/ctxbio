# Contributing

Start with a focused issue or pull request. Include a synthetic example of the scientific
distinction at risk, an expected outcome and a regression test. Use Python 3.10+ in a virtual environment.

```bash
python -m pip install -e ".[dev]"
pytest -q
ruff check src tests examples
ruff format --check src tests examples
mypy src
ctxbio demo
ctxbio bench
python examples/replay.py
python -m build
twine check --strict dist/*
```

- Keep real patient data, credentials and private research out of the repository.
- Keep model and service calls outside the compiler. Explicitly document changes to determinism, costs and output contracts.
- Preserve checkpoint compatibility or include a migration, version change and replay tests.
- For benchmark changes, version the fixture and report both successful and failed cases. Record the tokenizer backend.
- Update the user guide and changelog with API changes. Report sensitive bugs through [SECURITY.md](SECURITY.md).

## Maintainers

Keep package metadata, the module version and CITATION.cff in sync. Tag a tested commit and attach
the wheel, source distribution and checksums to a GitHub release. Publication to PyPI is a separate
manual workflow on main. Configure a trusted publisher for project `ctxbio`, owner `Kayariyan28`,
repository `ctxbio`, workflow `publish.yml` and environment `pypi`. Require trusted approvers on
the environment. Run the workflow with an existing version tag and verify a clean install.
The downloads button links to the pepy.tech search page. Verify that a project page and badge work before linking to them directly.
