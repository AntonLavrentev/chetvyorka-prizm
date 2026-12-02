"""Сверка подписи с эталонами ноды (generateToken) на одноразовых фразах из _tokens.txt."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from prizm_sign import public_key, sign  # noqa: E402


def decode_token(tok):
    return b"".join(int(tok[i:i + 8], 32).to_bytes(5, "little") for i in range(0, len(tok), 8))


ok = 0
lines = [l.strip().lstrip("﻿") for l in open(os.path.join(os.path.dirname(__file__), "_tokens.txt"), encoding="utf-8") if l.strip()]
for line in lines:
    sp, tok = line.split("|")
    raw = decode_token(tok)
    pk, ts, sig = raw[:32], raw[32:36], raw[36:100]
    good = public_key(sp) == pk and sign(b"abc" + pk + ts, sp) == sig
    ok += good
print(f"Подпись совпала с нодой: {ok} из {len(lines)}")
if ok != len(lines):
    sys.exit(1)
