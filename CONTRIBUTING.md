# Contributing to healthcare-agent-kit

Thank you for contributing to `healthcare-agent-kit`. Please read `CODE_OF_CONDUCT.md` before participating.

## Zero-PHI Rules

- Never commit PHI, patient identifiers, real organization data, or cloud credentials.
- All fixtures and TLA+/SQLite traces must remain strictly synthetic.

## Running Checks

```bash
python3 scripts/check_kit.py
```

## Pull Request Guidelines

- Keep changes minimal and verify all 4 gates in `scripts/check_kit.py` pass locally (Terraform HCL, drift lock, tamper oracle, and TLA+/SQLite trace replay).
- Report security issues privately to `hello@8020lab.com`.
