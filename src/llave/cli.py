"""``llave``: the seller's command line. Make keys, issue licenses, migrate stores."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .keys import InvalidKey, decode_key, generate_keypair, issue_key, public_key_of, verify_key
from .legacy import build_allowlist, read_keys_csv

DEFAULT_PRIVATE = "llave-private.key"

SNIPPET = '''"""License check for {app}, made with `llave init`.

Safe to commit: it only holds your PUBLIC key. Keep {private_name} secret.
"""

import sys

from llave import Gate, Offline

PUBLIC_KEY = "{public}"

gate = Gate(
    "{app}",
    Offline(PUBLIC_KEY, "{app}"),
    buy_url="https://buy.stripe.com/your-payment-link",  # where people pay you
    plans={{"pro": []}},  # plan name -> extra features it unlocks
    activate_hint="{app} license activate <your-key>",
)


def handle_license_command(argv: list[str] = sys.argv[1:]) -> None:
    """Call this first in your CLI: `{app} license activate <key>`, `status`, `deactivate`."""
    if argv[:1] == ["license"]:
        sys.exit(gate.run_cli(argv[1:]))


# Then, anywhere in your tool:
#     if gate.has("pro"):
#         ...  # the paid feature
#     else:
#         print(gate.locked_message("pro"))
'''


def _utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def _write_secret(path: Path, text: str) -> None:
    path.write_text(text + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _private_key(args) -> str:
    from_env = os.environ.get("LLAVE_PRIVATE_KEY", "").strip()
    if from_env:
        return from_env
    path = Path(args.private_key)
    if not path.exists():
        raise SystemExit(f"error: no private key at {path}. Run `llave keygen` or set LLAVE_PRIVATE_KEY.")
    return path.read_text(encoding="utf-8").strip()


def _date(epoch) -> str:
    if epoch is None:
        return "never"
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%d")


def cmd_keygen(args) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        raise SystemExit(
            f"error: {out} already exists. Losing it means you can't issue keys: use --force to replace."
        )
    private, public = generate_keypair()
    _write_secret(out, private)
    print(f"Private key saved to {out}  (keep it secret, never commit it)")
    print(f"Public key (put it in your tool): {public}")
    return 0


def cmd_init(args) -> int:
    folder = Path(args.dir)
    folder.mkdir(parents=True, exist_ok=True)
    private_path = folder / DEFAULT_PRIVATE
    module = folder / f"{args.app.replace('-', '_')}_license.py"
    if private_path.exists():
        public = public_key_of(private_path.read_text(encoding="utf-8").strip())
        print(f"Using the existing private key in {private_path}")
    else:
        private, public = generate_keypair()
        _write_secret(private_path, private)
        print(f"Created {private_path}  (secret: it mints licenses)")
    if module.exists() and not args.force:
        raise SystemExit(f"error: {module} already exists (use --force to replace it)")
    module.write_text(
        SNIPPET.format(app=args.app, public=public, private_name=DEFAULT_PRIVATE), encoding="utf-8"
    )
    print(f"Created {module}  (license check for your tool)")
    gitignore = folder / ".gitignore"
    lines = gitignore.read_text(encoding="utf-8").splitlines() if gitignore.exists() else []
    if DEFAULT_PRIVATE not in lines:
        with gitignore.open("a", encoding="utf-8") as handle:
            if lines and lines[-1].strip():
                handle.write("\n")
            handle.write(f"{DEFAULT_PRIVATE}\n")
        print(f"Added {DEFAULT_PRIVATE} to {gitignore}")
    print()
    print("Next:")
    print(f'  1. Sell a license:  llave issue --app {args.app} --to "buyer@example.com"')
    print(f"  2. In your tool:    from {module.stem} import gate, handle_license_command")
    return 0


def cmd_issue(args) -> int:
    key = issue_key(
        _private_key(args),
        args.app,
        args.to,
        plan=args.plan,
        days=args.days,
        features=args.feature or [],
    )
    if args.json:
        print(json.dumps({"key": key, "app": args.app, "to": args.to, "plan": args.plan}))
    else:
        print(key)
    return 0


def cmd_inspect(args) -> int:
    try:
        data, _ = decode_key(args.key)
    except InvalidKey as err:
        print(f"invalid: {err}")
        return 1
    print(f"app:      {data.get('app')}")
    print(f"customer: {data.get('sub')}")
    print(f"plan:     {data.get('plan')}")
    if data.get("ft"):
        print(f"features: {', '.join(data['ft'])}")
    print(f"issued:   {_date(data.get('iat'))}")
    print(f"expires:  {_date(data.get('exp'))}")
    if not args.public_key:
        print("signature: not checked (pass --public-key)")
        return 0
    try:
        verify_key(args.public_key, args.key, app=args.app)
    except InvalidKey as err:
        print(f"signature: INVALID ({err})")
        return 1
    except ValueError as err:
        print(f"error: {err}")
        return 1
    print("signature: valid")
    return 0


def cmd_legacy(args) -> int:
    try:
        keys = read_keys_csv(args.csv, column=args.column)
    except (OSError, ValueError) as err:
        raise SystemExit(f"error: {err}") from err
    if not keys:
        raise SystemExit("error: the file has no keys")
    data = build_allowlist(_private_key(args), args.app, keys, plan=args.plan, source=args.source)
    Path(args.out).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    print(f"Saved {len(data['hashes'])} keys (hashed and signed) to {args.out}")
    print(f'Ship it with your tool: Offline(PUBLIC_KEY, "{args.app}", legacy="{args.out}")')
    return 0


def cmd_claim_server(args) -> int:
    from .claim import StripeClaims

    secret = os.environ.get("STRIPE_SECRET_KEY", "").strip()
    if not secret:
        raise SystemExit(
            "error: set STRIPE_SECRET_KEY (a restricted key with read access to Checkout Sessions)"
        )
    claims = StripeClaims(
        secret,
        _private_key(args),
        args.app,
        plan=args.plan,
        days=args.days,
        features=tuple(args.feature or ()),
        payment_links=set(args.payment_link or ()),
    )
    server = claims.server(args.host, args.port)
    host, port = server.server_address[:2]
    mode = "TEST mode" if claims.test_mode else "LIVE mode"
    print(f"llave claim server for {args.app} ({mode}) on http://{host}:{port}")
    print("Payment Link > After payment > redirect to: <this server>/claim?session_id={CHECKOUT_SESSION_ID}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="llave", description="License keys for the AI tool you sell.")
    parser.add_argument("--version", action="version", version=f"llave {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def private_option(p):
        p.add_argument(
            "--private-key",
            default=DEFAULT_PRIVATE,
            help=f"file with your private key (default {DEFAULT_PRIVATE}; env LLAVE_PRIVATE_KEY wins)",
        )

    p = sub.add_parser("init", help="set up licensing in your project (keys + a ready-to-import module)")
    p.add_argument("app", help="your tool's name, e.g. haiku")
    p.add_argument("--dir", default=".", help="project folder (default: here)")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("keygen", help="create a signing key pair")
    p.add_argument("--out", default=DEFAULT_PRIVATE)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_keygen)

    p = sub.add_parser("issue", help="make a license key for a buyer")
    p.add_argument("--app", required=True)
    p.add_argument("--to", required=True, help="who bought it (email, name or order id)")
    p.add_argument("--plan", default="pro")
    p.add_argument("--days", type=float, help="valid for N days (default: forever)")
    p.add_argument("--feature", action="append", help="extra feature to unlock (repeatable)")
    p.add_argument("--json", action="store_true")
    private_option(p)
    p.set_defaults(func=cmd_issue)

    p = sub.add_parser("inspect", help="show what a key contains and check its signature")
    p.add_argument("key")
    p.add_argument("--public-key")
    p.add_argument("--app")
    p.set_defaults(func=cmd_inspect)

    p = sub.add_parser("legacy", help="turn keys sold on another store (CSV) into a signed allowlist")
    p.add_argument("csv")
    p.add_argument("--app", required=True)
    p.add_argument("--out", default="legacy.json")
    p.add_argument("--plan", default="pro")
    p.add_argument("--column", help="name of the key column (auto-detected)")
    p.add_argument("--source", default="", help="where the keys came from, e.g. lemonsqueezy")
    private_option(p)
    p.set_defaults(func=cmd_legacy)

    p = sub.add_parser("claim-server", help="show keys on the thank-you page of a Stripe Payment Link")
    p.add_argument("--app", required=True)
    p.add_argument("--plan", default="pro")
    p.add_argument("--days", type=float)
    p.add_argument("--feature", action="append")
    p.add_argument("--payment-link", action="append", help="only accept these Payment Link ids (plink_...)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    private_option(p)
    p.set_defaults(func=cmd_claim_server)
    return parser


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
