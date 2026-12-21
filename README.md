# llave 🔑

**License keys for the AI tool you sell.** Turn a Python CLI or local app into a product with a free mode, a paid mode and per-machine activation, in about 15 lines. Bring any store (Polar, Gumroad, Lemon Squeezy) or no store at all: llave can sign keys itself, check them offline and hand them out on your Stripe thank-you page.

[![ci](https://github.com/victorbarrera1/llave/actions/workflows/ci.yml/badge.svg)](https://github.com/victorbarrera1/llave/actions/workflows/ci.yml)
[![license MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey)

![demo of llave: free mode, issuing a key, activating it and unlocking pro](docs/demo.gif)

```bash
pip install git+https://github.com/victorbarrera1/llave
llave init my-tool      # signing keys + a license module ready to import
```

## Why

You built something useful with AI: a caption writer, a transcriber, a code helper. People would pay for it. Then you hit the boring part: license keys.

- **Stores don't agree on anything.** Polar, Gumroad and Lemon Squeezy each have their own license API, fields and gotchas. Switching store means rewriting your tool.
- **Your store can disappear.** Lemon Squeezy stopped taking new sellers on 16 Nov 2026 and stops charging on 31 Mar 2027. Stripe's replacement doesn't create license keys at all.
- **"The key exists" isn't "the key is valid".** A refunded or charged-back Gumroad purchase still verifies, and Gumroad can't tell one machine from another.
- **Online-only checks lock out paying users** on a plane, and full licensing platforms are overkill when you're selling your first 10 copies.

llave is one small library (one dependency: `cryptography`) that sits between your tool and whichever store you use.

## What it does

| | |
|---|---|
| **Signed keys, no server** | `llave issue` mints Ed25519-signed keys. Your tool checks them offline with the public key. Sell through *any* checkout: Stripe Payment Links, Mercado Pago, Ko-fi, a bank transfer. |
| **Store providers** | `Polar`, `Gumroad` and `LemonSqueezy`, behind one interface. Switch with one line. |
| **Per-machine activation** | Polar activations are tied to a private machine fingerprint, so its activation limit is a real seat limit. Lemon Squeezy instances too. |
| **Free and paid modes** | `gate.has("pro")`, `@gate.requires("export")`, plans that map to features. |
| **Offline grace** | Re-checks every 24 h. If the store can't be reached, keeps working for 7 days since the last good answer. |
| **Refunds and revocations** | Refunded, charged-back, disputed, revoked, expired and lapsed-subscription keys stop working at the next check. |
| **Store migration** | `llave legacy` turns the keys you already sold into a signed list of hashes. Old buyers keep working after the old store is gone. `AnyOf(...)` accepts several stores at once. |
| **Keys on the Stripe thank-you page** | `llave claim-server` shows the buyer their key right after a Stripe Payment Link checkout. No database: the same purchase always gets the same key. |
| **A `license` command for free** | `mytool license activate <key>`, `status`, `deactivate`, with messages written for buyers. |

## Install

```bash
pip install git+https://github.com/victorbarrera1/llave   # or: uv add git+https://github.com/victorbarrera1/llave
```

llave is not on PyPI yet, so it installs from GitHub.

Python 3.10+ on Linux, macOS and Windows.

## Quick start (sell with signed keys)

**1. Set up your project** (once):

```bash
llave init my-tool
```

This creates `llave-private.key` (keep it secret, it's added to `.gitignore`) and `my_tool_license.py`, which holds your **public** key and a ready-made `gate`.

**2. Use it in your tool:**

```python
from my_tool_license import gate, handle_license_command


def main():
    handle_license_command()  # handles: my-tool license activate <key> | status | deactivate
    if gate.has("pro"):
        run_the_paid_feature()
    else:
        print(gate.locked_message("pro"))  # tells the user where to buy and how to activate
```

**3. Sell a copy.** Someone pays you, you run:

```bash
llave issue --app my-tool --to buyer@example.com            # lifetime license
llave issue --app my-tool --to buyer@example.com --days 365 --plan team
```

and send them the key. They run `my-tool license activate LLAVE-...` once. Done.

A key unlocks its own plan name plus the features you list for that plan, so a `team` key doesn't pass `gate.has("pro")` until you say so in `my_tool_license.py`: `plans={"pro": [], "team": ["pro"]}`.

Try the whole flow with the [captions example](examples/captions).

## Use a store instead

Same `Gate`, different provider:

```python
from llave import Gate, Polar, Gumroad, LemonSqueezy

gate = Gate("my-tool", Polar(organization_id="your-org-uuid"), buy_url="https://polar.sh/your-org")
gate = Gate(
    "my-tool", Gumroad(product_id="your-product-id", max_uses=3), buy_url="https://you.gumroad.com/l/my-tool"
)
gate = Gate("my-tool", LemonSqueezy(product_id=12345, store_id=678), buy_url="https://...")
```

None of them need an API token inside your tool: they use each store's public license endpoints.

| Provider | Per-machine limit | Works offline | Notes |
|---|---|---|---|
| `Offline` (signed keys) | no (one key, any machine) | always | No account, no fees beyond your checkout. Expiry and features live inside the key. |
| `Polar` | yes, real seats | 7-day grace | Uses `conditions` so an activation only validates on its own machine. `sandbox=True` for testing. |
| `LemonSqueezy` | yes, instances | 7-day grace | Checks `product_id` (and `store_id`), otherwise *any* Lemon Squeezy key would unlock your tool. Shutting down 31 Mar 2027. |
| `Gumroad` | soft (`max_uses`, global count) | 7-day grace | Rejects refunded, charged-back, disputed and lapsed purchases. |

## Leaving Lemon Squeezy (or any store)

Export the license keys you sold to CSV, then:

```bash
llave legacy keys.csv --app my-tool --source lemonsqueezy     # writes legacy.json
```

`legacy.json` contains only SHA-256 hashes, signed with your private key, so it's safe to ship in your package and can't be edited to add keys. Then accept both old and new buyers:

```python
from llave import AnyOf, Gate, Offline, Polar

gate = Gate(
    "my-tool",
    AnyOf(
        Polar(organization_id="your-org-uuid"),  # new sales
        Offline(PUBLIC_KEY, "my-tool", legacy="legacy.json"),  # everyone who bought on Lemon Squeezy
    ),
)
```

## Keys on your Stripe thank-you page

Stripe Payment Links take the money but don't create license keys. `llave claim-server` does:

```bash
export STRIPE_SECRET_KEY=rk_test_...     # restricted key: read access to Checkout Sessions only
export LLAVE_PRIVATE_KEY="$(cat llave-private.key)"
llave claim-server --app my-tool --plan pro --payment-link plink_123 --host 0.0.0.0
```

In the Payment Link, set **After payment → Don't show confirmation page → redirect** to
`https://your-server/claim?session_id={CHECKOUT_SESSION_ID}`. The server asks Stripe whether that session was paid and for that Payment Link, then shows the key with a copy button. There's no database: Ed25519 signatures are deterministic, so reloading the page shows the same key. `GET /claim.json?session_id=...` returns JSON if you'd rather build your own page. It runs anywhere Python runs (a small VPS, Render, Fly.io); put it behind HTTPS.

Use test mode (`sk_test_` / `rk_test_`) until you're ready; the page says so when it is.

## Configuration

```python
Gate(
    "my-tool",  # app name: keys for another app won't work here
    provider,
    buy_url="https://...",  # shown when something is locked
    plans={"pro": ["export", "batch"], "team": ["export", "batch", "seats"]},
    grace_days=7,  # how long to keep working when the store can't be reached
    recheck_hours=24,  # how often to ask the store again
    activate_hint="my-tool license activate <your-key>",
)
```

| Environment variable | What it does |
|---|---|
| `LLAVE_HOME` | Where activated licenses are stored. Default: `~/.config/llave`, `~/Library/Application Support/llave` or `%APPDATA%\llave`. |
| `LLAVE_PRIVATE_KEY` | Your private key as text, for `issue`, `legacy` and `claim-server` (handy in CI or on a server). |
| `LLAVE_FINGERPRINT` | Overrides the machine fingerprint (tests, containers). |
| `STRIPE_SECRET_KEY` | For `claim-server`. |

### Seller CLI

| Command | |
|---|---|
| `llave init APP` | Signing keys and a license module for your project. |
| `llave keygen` | Just the key pair. |
| `llave issue --app APP --to WHO [--plan P] [--days N] [--feature F]` | Mint a key. |
| `llave inspect KEY [--public-key PK --app APP]` | Read a key and check its signature. |
| `llave legacy CSV --app APP` | Signed allowlist of keys sold elsewhere. |
| `llave claim-server --app APP` | Keys on the Stripe thank-you page. |

## What llave protects, and what it doesn't

llave makes paying the easy path. It is **not DRM.** Anyone who controls the machine can edit your Python code and remove the check; no license library for interpreted code can stop that. What it does guarantee:

- Keys can't be forged or edited without your private key (Ed25519).
- The local license file is bound to the machine with an HMAC: copying it to another computer or editing it invalidates it.
- The machine fingerprint is a salted hash: raw hardware ids never leave the computer, and two tools can't link the same user.
- No store API tokens or secrets ship inside your tool.

## Contributing

Issues and PRs are welcome, especially new providers (Paddle, Creem, Dodo Payments, Mercado Pago) and claim pages for other checkouts. See [CONTRIBUTING.md](CONTRIBUTING.md). Development happens on `develop` with git flow; every PR runs the tests on Linux, macOS and Windows.

## License

[MIT](LICENSE) © Victor Barrera
