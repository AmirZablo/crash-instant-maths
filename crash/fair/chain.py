"""Provably fair crash: SHA-256 hash chain and the crash point of a game hash.

Conventions follow Bustabit's current ("v2") open-source verifier exactly; only
rho and the cap differ (Bustabit: rho = 99%, no cap):

  * Chain. From a secret seed s, h_N = SHA-256(s) and h_{i} = SHA-256(h_{i+1})
    on the RAW 32 bytes. Games are played in reverse order of generation:
    game 1 uses h_1, game 2 uses h_2, ... The terminating hash
    T = SHA-256(h_1) is published before game 1, so the operator is committed
    to every future game: SHA-256 applied i times to game i's hash gives T.
  * Salt. The lowercase hex hash of a Bitcoin block mined after T is published
    (the "seeding event"), so the operator cannot have chosen a favourable chain.
  * Crash point. HMAC-SHA256(key = salt as ASCII/UTF-8 text, message = raw game
    hash). The first 13 hex characters of the HMAC (its top 52 bits) are k, and
    M = clamp(floor(p / (1 - k / 2**52)), 1.00x, C) in double precision
    (crash/maths/crashpoint.py).
"""
from __future__ import annotations

import hashlib
import hmac

from crash.maths.crashpoint import crash_float

N_BITS = 52


def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def k_of(game_hash: bytes, salt: str) -> int:
    """The 52-bit integer k of a game: top 52 bits of HMAC-SHA256(salt, hash)."""
    mac = hmac.new(salt.encode(), game_hash, hashlib.sha256).hexdigest()
    return int(mac[: N_BITS // 4], 16)


def crash_of(game_hash: bytes, salt: str, p: int, cap: int) -> int:
    """Crash point of a game, in multiplier cents."""
    return crash_float(k_of(game_hash, salt), p, N_BITS, cap)


def generate(seed: bytes, n: int, anchor_every: int = 0):
    """Generate a chain of n game hashes from a secret seed.

    Returns (terminating_hash, anchors) where anchors maps game number -> hash
    for every `anchor_every`-th game (and game 1 and game n); the full chain is
    never stored. h_n = SHA-256(seed) is game n; hashing down gives game 1.
    """
    h = sha256(seed)
    anchors = {}
    for game in range(n, 0, -1):
        if game == n or game == 1 or (anchor_every and game % anchor_every == 0):
            anchors[game] = h
        if game > 1:
            h = sha256(h)
    return sha256(h), anchors


def game_hashes(seed: bytes, n: int) -> list[bytes]:
    """All n game hashes in playing order (game 1 first). For tests and small chains."""
    out = [sha256(seed)]
    for _ in range(n - 1):
        out.append(sha256(out[-1]))
    return out[::-1]


def walk_to(game_hash: bytes, target: bytes, max_steps: int) -> int | None:
    """Number of SHA-256 steps from game_hash to target (its game number when
    target is the terminating hash), or None within max_steps."""
    h = game_hash
    for i in range(1, max_steps + 1):
        h = sha256(h)
        if h == target:
            return i
    return None
