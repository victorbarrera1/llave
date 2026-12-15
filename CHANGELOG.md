# Changelog

All notable changes to llave are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.1] - 2026-12-15

### Fixed

- The machine fingerprint no longer changes on every run on machines without a readable MAC address (containers, some VMs). Before, the license file stopped validating and the buyer lost their activation each time they opened the tool.
- README: a key for another plan (like `team`) only unlocks `gate.has("pro")` if `plans` says so.

## [0.1.0] - 2026-12-15

### Added

- Offline license keys signed with Ed25519 (`issue_key`, `verify_key`), with plans, features and optional expiry.
- `Gate`: per-machine activation, plans mapped to features, `has`, `require`, the `requires` decorator, a daily re-check and a 7-day offline grace period.
- A `license` subcommand for your tool (`activate`, `status`, `deactivate`) through `Gate.run_cli`.
- Local license file bound to the machine with an HMAC and a salted machine fingerprint.
- Providers: `Offline`, `Polar`, `Gumroad`, `LemonSqueezy`, and `AnyOf` to accept several stores during a migration.
- `llave legacy`: a signed allowlist of hashed keys sold on another store, so old buyers keep working after it closes.
- `llave claim-server`: shows the license key on the thank-you page of a Stripe Payment Link, with no database.
- Seller CLI: `init`, `keygen`, `issue`, `inspect`, `legacy`, `claim-server`.
- Example: a caption writer with a free and a pro mode.
- CI on Python 3.10 to 3.14 on Linux, plus macOS and Windows.

[Unreleased]: https://github.com/victorbarrera1/llave/compare/v0.1.1...develop
[0.1.1]: https://github.com/victorbarrera1/llave/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/victorbarrera1/llave/releases/tag/v0.1.0
