"""The modem's web page hides Wi-Fi keys and account passwords with CryptoJS ``AES.encrypt(text, passphrase)``:
the OpenSSL "Salted__" format (MD5 key derivation, AES-256-CBC) in base64.

The passphrase comes from the ``acsRandom`` value of ``GET_WEB_INIT_CFG``: ``acsRandom[6:]`` without its last
7 characters. The encrypted text is cut into 64-character pieces joined by a literal backslash + ``n``, exactly
as the page does.

Only a few dozen bytes are ever processed, so a small pure-Python AES is used instead of adding a dependency
(the .exe stays the same size). It is checked against the FIPS-197 test vector in tests/test_modem_tools.py.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Optional

# ---------------------------------------------------------------- AES-256 (FIPS-197)


def _build_sbox() -> list[int]:
    sbox = [0] * 256
    p = q = 1
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)  # p * 3
        q ^= (q << 1) & 0xFF  # q / 3
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        if q & 0x80:
            q ^= 0x09
        rot = lambda x, n: ((x << n) | (x >> (8 - n))) & 0xFF  # noqa: E731
        sbox[p] = (q ^ rot(q, 1) ^ rot(q, 2) ^ rot(q, 3) ^ rot(q, 4) ^ 0x63) & 0xFF
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


_SBOX = _build_sbox()
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i


def _xtime(a: int) -> int:
    a <<= 1
    return (a ^ 0x11B) & 0xFF if a & 0x100 else a


def _mul(a: int, b: int) -> int:
    out = 0
    while b:
        if b & 1:
            out ^= a
        a = _xtime(a)
        b >>= 1
    return out


_MUL = {n: [_mul(x, n) for x in range(256)] for n in (2, 3, 9, 11, 13, 14)}


def _expand_key(key: bytes) -> list[list[int]]:
    if len(key) != 32:
        raise ValueError("AES-256 needs a 32 byte key")
    nk, rounds = 8, 14
    w = [list(key[4 * i : 4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (rounds + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = [_SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        elif i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r : 4 * r + 4], []) for r in range(rounds + 1)]


def _encrypt_block(block: bytes, rk: list[list[int]]) -> bytes:
    s = [b ^ k for b, k in zip(block, rk[0])]
    for r in range(1, 15):
        s = [_SBOX[b] for b in s]
        s = [s[4 * ((c + row) % 4) + row] for c in range(4) for row in range(4)]  # shift rows
        if r < 14:
            m2, m3 = _MUL[2], _MUL[3]
            out = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c : 4 * c + 4]
                out += [m2[a0] ^ m3[a1] ^ a2 ^ a3, a0 ^ m2[a1] ^ m3[a2] ^ a3, a0 ^ a1 ^ m2[a2] ^ m3[a3], m3[a0] ^ a1 ^ a2 ^ m2[a3]]
            s = out
        s = [b ^ k for b, k in zip(s, rk[r])]
    return bytes(s)


def _decrypt_block(block: bytes, rk: list[list[int]]) -> bytes:
    s = [b ^ k for b, k in zip(block, rk[14])]
    for r in range(13, -1, -1):
        out = [0] * 16  # inverse shift rows
        for c in range(4):
            for row in range(4):
                out[4 * ((c + row) % 4) + row] = s[4 * c + row]
        s = [_INV_SBOX[b] for b in out]
        s = [b ^ k for b, k in zip(s, rk[r])]
        if r > 0:
            m9, m11, m13, m14 = _MUL[9], _MUL[11], _MUL[13], _MUL[14]
            out = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c : 4 * c + 4]
                out += [
                    m14[a0] ^ m11[a1] ^ m13[a2] ^ m9[a3],
                    m9[a0] ^ m14[a1] ^ m11[a2] ^ m13[a3],
                    m13[a0] ^ m9[a1] ^ m14[a2] ^ m11[a3],
                    m11[a0] ^ m13[a1] ^ m9[a2] ^ m14[a3],
                ]
            s = out
    return bytes(s)


def aes256_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    rk = _expand_key(key)
    pad = 16 - len(data) % 16
    data += bytes([pad]) * pad
    out, prev = b"", iv
    for i in range(0, len(data), 16):
        prev = _encrypt_block(bytes(a ^ b for a, b in zip(data[i : i + 16], prev)), rk)
        out += prev
    return out


def aes256_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data or len(data) % 16:
        raise ValueError("bad length")
    rk = _expand_key(key)
    out, prev = b"", iv
    for i in range(0, len(data), 16):
        block = data[i : i + 16]
        out += bytes(a ^ b for a, b in zip(_decrypt_block(block, rk), prev))
        prev = block
    pad = out[-1]
    if not 1 <= pad <= 16 or out[-pad:] != bytes([pad]) * pad:
        raise ValueError("bad padding")
    return out[:-pad]


# ---------------------------------------------------------------- the modem's wire format


def passphrase(acs_random: str) -> Optional[str]:
    tail = (acs_random or "")[6:]
    return tail[:-7] if len(tail) > 7 else None


def _derive_key_iv(pass_bytes: bytes, salt: bytes) -> tuple[bytes, bytes]:
    """OpenSSL EVP_BytesToKey with MD5 and one round: 32 key bytes + 16 IV bytes."""
    block, allbytes = b"", b""
    while len(allbytes) < 48:
        block = hashlib.md5(block + pass_bytes + salt).digest()
        allbytes += block
    return allbytes[:32], allbytes[32:48]


def encrypt(plain: str, key_phrase: str, salt: Optional[bytes] = None) -> str:
    salt = salt if salt is not None else secrets.token_bytes(8)
    key, iv = _derive_key_iv(key_phrase.encode("utf-8"), salt)
    body = aes256_cbc_encrypt(key, iv, plain.encode("utf-8"))
    b64 = base64.b64encode(b"Salted__" + salt + body).decode("ascii")
    return "\\n".join(b64[i : i + 64] for i in range(0, len(b64), 64))  # two characters: backslash, n


def decrypt(text: str, key_phrase: str) -> Optional[str]:
    """None when the text is not valid for this passphrase (wrong key, empty, not encrypted)."""
    try:
        clean = "".join(text.replace("\\n", "").split())
        raw = base64.b64decode(clean, validate=True)
        if len(raw) < 32 or raw[:8] != b"Salted__":
            return None
        key, iv = _derive_key_iv(key_phrase.encode("utf-8"), raw[8:16])
        return aes256_cbc_decrypt(key, iv, raw[16:]).decode("utf-8")
    except Exception:
        return None
