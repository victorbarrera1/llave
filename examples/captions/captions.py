"""captions: an AI caption writer for small shops, sold with llave.

    python captions.py "handmade soy candles, lavender"            # free: 1 caption
    python captions.py "handmade soy candles" -n 5 --hashtags       # pro
    python captions.py license activate <key>                       # unlock pro

The "model" here is simulated so the example runs anywhere, with no API key
and no cost. Swap `write_captions` for a call to your favorite model.
"""

from __future__ import annotations

import argparse
import hashlib
import sys

from llave import Gate, Offline

# Public key of the demo seller. Safe to ship: it can only *check* keys.
PUBLIC_KEY = "syqXDzZy1qIsv_l68KPvaQL-0MM7IvXl-MosuCAg8EQ"

gate = Gate(
    "captions",
    Offline(PUBLIC_KEY, "captions"),
    buy_url="https://buy.stripe.com/test_demo",
    plans={"pro": ["many", "hashtags", "tones"]},
    activate_hint="python captions.py license activate <your-key>",
)

OPENERS = {
    "warm": ["Made by hand, made for you:", "A little something for your day:", "Slow mornings start with"],
    "bold": ["Stop scrolling.", "Your new favorite thing:", "Meet the upgrade you deserve:"],
    "fun": ["Okay, but have you seen", "Plot twist:", "Not to be dramatic, but"],
}
CLOSERS = ["Link in bio.", "DM us to order.", "Only a few left.", "Shipping this week."]


def write_captions(product: str, n: int, tone: str) -> list[str]:
    """Simulated model: deterministic, so the demo looks the same every run."""
    seed = int(hashlib.sha256(f"{product}|{tone}".encode()).hexdigest(), 16)
    openers, out = OPENERS[tone], []
    for i in range(n):
        opener = openers[(seed + i) % len(openers)]
        closer = CLOSERS[(seed // 7 + i) % len(CLOSERS)]
        out.append(f"{opener} {product}. {closer}")
    return out


def hashtags(product: str) -> str:
    words = [w.strip(",.").lower() for w in product.split() if len(w) > 3]
    return " ".join(f"#{w}" for w in words[:4]) + " #smallbusiness"


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["license"]:
        return gate.run_cli(argv[1:])

    parser = argparse.ArgumentParser(prog="captions", description="Social media captions for your products.")
    parser.add_argument("product", help="what you sell, in a few words")
    parser.add_argument("-n", type=int, default=1, help="how many captions (pro: up to 10)")
    parser.add_argument("--tone", choices=sorted(OPENERS), default="warm", help="pro: bold or fun")
    parser.add_argument("--hashtags", action="store_true", help="pro: add hashtags")
    args = parser.parse_args(argv)

    wants_pro = args.n > 1 or args.tone != "warm" or args.hashtags
    if wants_pro and not gate.has("pro"):
        print(gate.locked_message("pro"), file=sys.stderr)
        print("\nFree version:", file=sys.stderr)
        args.n, args.tone, args.hashtags = 1, "warm", False

    for caption in write_captions(args.product, min(args.n, 10), args.tone):
        print(f"- {caption}" + (f"\n  {hashtags(args.product)}" if args.hashtags else ""))
    if gate.license and gate.license.offline:
        print("(offline: license will be checked again next time)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
