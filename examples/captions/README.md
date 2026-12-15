# Example: captions

A tiny "AI" caption writer for small shops, with a free mode and a paid **pro** mode,
licensed with llave in about 15 lines (see the top of [`captions.py`](captions.py)).

```bash
pip install llave
python captions.py "handmade soy candles, lavender"              # free
python captions.py "handmade soy candles" -n 3 --tone fun        # asks for a license

# Be the seller: issue a key with the demo private key
llave issue --app captions --to "you@example.com" --private-key demo-seller.key

python captions.py license activate LLAVE-...
python captions.py "handmade soy candles" -n 3 --tone fun --hashtags
python captions.py license status
```

`demo-seller.key` is a **demo** private key committed on purpose so you can try the
whole flow. Never commit your real one: `llave init` adds it to `.gitignore` for you.

The model is simulated (no API key, no cost). Replace `write_captions` with a call to
the model you like.
