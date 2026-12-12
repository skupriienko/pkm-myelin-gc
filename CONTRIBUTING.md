# Contributing

Thank you for contributing!

## Development Setup

```bash
python -m pip install -e ".[dev]"
make verify
```

## Standards

- Zero third-party runtime dependencies in `[project].dependencies`.
- Pure Safe Rust (`#![forbid(unsafe_code)]`) when a Rust core is present.
- All 5 test tiers (`unit`, `integration`, `property`, `fuzz`, `mutation`) must pass under `pytest -W error`.
- `ruff check src tests` and `mypy --strict src/<pkg>` must pass with zero warnings.
- Never commit build artifacts, caches, or local filesystem paths.
