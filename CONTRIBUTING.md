# Contributing to llave

Thanks for helping! llave is small on purpose: one runtime dependency (`cryptography`), Python 3.10+, and code a seller can read before trusting it with their income.

## Setup

```bash
git clone https://github.com/victorbarrera1/llave && cd llave
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

Tests never call a real store or Stripe: providers take a `transport` function, and `tests/fakes.py` has fake ones. Please keep it that way.

## Branches (git flow)

- `main` holds released versions only, each one tagged (`v0.1.0`, ...).
- `develop` is where the next version comes together.
- Work on `feature/<short-name>` branches created from `develop`, and open your PR against `develop`.
- Releases go through `release/<version>` and are merged into `main` and back into `develop`.
- Urgent fixes for a release go through `hotfix/<version>` from `main`.

## Commits

Small commits, one topic each, in the form `type(scope): description`, for example `feat(providers): add Paddle`. Types: `feat`, `fix`, `docs`, `test`, `refactor`, `chore`.

## Adding a provider

1. Subclass `Provider` in `src/llave/providers/` and implement `activate`, `validate` and `deactivate`.
2. Raise `Rejected` with a clear message for the buyer when a key is invalid, refunded or revoked, and `Unavailable` when the store can't be reached, so the offline grace period applies.
3. Use only endpoints that don't need a secret API token: the provider runs on the buyer's machine.
4. Add tests with recorded or documented responses, and a row to the README table.

## What makes a good PR

- A test for every behavior change.
- No new runtime dependencies. Dev-only tools are fine.
- Update `CHANGELOG.md` under **Unreleased**.

## Security

If you find a way to forge keys or bypass a check that llave claims to enforce (see "What llave protects" in the README), please open an issue without the exploit details and ask for a private contact first.
