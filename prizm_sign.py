"""Подпись PRIZM (схема NXT: Curve25519 / EC-KCDSA) на сервере бота.
Секретная фраза не покидает сервер: в ноду уходит только подписанная транзакция.
Алгоритм сверен с подписями ноды на одноразовых тестовых фразах (test_sign.py)."""
import hashlib

P = 2**255 - 19
Q = 2**252 + 27742317777372353535851937790883648493
A24 = 121665


def _sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p)
    return h.digest()


def _clamp(b):
    b = bytearray(b)
    b[0] &= 248
    b[31] &= 127
    b[31] |= 64
    return bytes(b)


def _le(b):
    return int.from_bytes(b, "little")


def _b(n):
    return (n % 2**256).to_bytes(32, "little")


def _ladder(k, u=9):
    x1, x2, z2, x3, z3, swap = u, 1, 0, u, 1, 0
    for t in reversed(range(255)):
        kt = (k >> t) & 1
        swap ^= kt
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = kt
        a = (x2 + z2) % P; aa = a * a % P; b = (x2 - z2) % P; bb = b * b % P; e = (aa - bb) % P
        c = (x3 + z3) % P; d = (x3 - z3) % P; da = d * a % P; cb = c * b % P
        x3 = (da + cb) ** 2 % P; z3 = x1 * (da - cb) ** 2 % P
        x2 = aa * bb % P; z2 = e * (aa + A24 * e) % P
    if swap:
        x2, z2 = x3, z3
    return x2 * pow(z2, P - 2, P) % P


def public_key(secret: str) -> bytes:
    return _b(_ladder(_le(_clamp(_sha(secret.encode())))))


# --- знак ключа: как в NXT, по чётности координаты v точки k*G (Монтгомери) ---
_D = -121665 * pow(121666, -1, P) % P
_I = pow(2, (P - 1) // 4, P)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, -1, P)
    x = pow(xx, (P + 3) // 8, P)
    if (x * x - xx) % P:
        x = x * _I % P
    return P - x if x % 2 else x


_BY = 4 * pow(5, -1, P) % P
_BASE = (_xrecover(_BY), _BY)
_SQ = pow(-486664 % P, (P + 3) // 8, P)
if (_SQ * _SQ + 486664) % P:
    _SQ = _SQ * _I % P


def _add(a, b):
    (x1, y1), (x2, y2) = a, b
    t = _D * x1 * x2 * y1 * y2
    return ((x1 * y2 + x2 * y1) * pow(1 + t, -1, P) % P, (y1 * y2 + x1 * x2) * pow(1 - t, -1, P) % P)


def _mul(k, pt):
    r = (0, 1)
    while k:
        if k & 1:
            r = _add(r, pt)
        pt = _add(pt, pt)
        k >>= 1
    return r


def _negate(k: int) -> bool:
    ex, ey = _mul(k, _BASE)
    u = (1 + ey) * pow(1 - ey, -1, P) % P
    v = _SQ * u * pow(ex, -1, P) % P
    return v % 2 == 1


def sign(message: bytes, secret: str, negate=None) -> bytes:
    k = _le(_clamp(_sha(secret.encode())))
    if negate is None:
        negate = _negate(k)
    s = pow(-k if negate else k, -1, Q)
    m = _sha(message)
    x = _clamp(_sha(m, _b(s)))
    y = _b(_ladder(_le(x)))
    h = _sha(m, y)
    v = (_le(x) - _le(h)) * s % Q
    return _b(v) + h
