"""Provably fair board: where the traps are, fixed before the first step.

The industry pattern (server seed, client seed, nonce), with an unbiased draw:

  * The operator picks a secret server seed and publishes SHA-256(server seed) first.
  * The player sets a client seed; the nonce counts the player's rounds.
  * Random bytes: HMAC-SHA256(key = server seed, message = "client:nonce:cursor") for
    cursor = 0, 1, 2, ...; each block gives eight 32-bit big-endian words.
  * A partial Fisher-Yates shuffle of the stones 0..24 (row-major) picks the m traps: for
    i = 0..m-1, j = i + uniform(25 - i), swap. uniform(n) is Lemire's method with rejection,
    so every index is exactly equally likely (the common float method, floor(u * n) from 32
    bits, is biased by up to n / 2**32).
  * After the round the server seed is revealed and anyone can recompute the board.
"""
from __future__ import annotations

import hashlib
import hmac


def commitment(server_seed: str) -> str:
    return hashlib.sha256(server_seed.encode()).hexdigest()


def words(server_seed: str, client_seed: str, nonce: int):
    """Endless stream of 32-bit words from the seeds."""
    cursor = 0
    while True:
        mac = hmac.new(server_seed.encode(), f"{client_seed}:{nonce}:{cursor}".encode(), hashlib.sha256).digest()
        for i in range(0, 32, 4):
            yield int.from_bytes(mac[i:i + 4], "big")
        cursor += 1


def uniform(n: int, stream) -> int:
    """Unbiased integer in [0, n) from 32-bit words (Lemire, with rejection)."""
    threshold = (1 << 32) % n          # = (2**32 - n) mod n
    while True:
        prod = next(stream) * n
        if (prod & 0xFFFFFFFF) >= threshold:
            return prod >> 32


def traps(server_seed: str, client_seed: str, nonce: int, m: int, n: int = 25) -> list[int]:
    """The m trap positions (0..n-1, row-major), in shuffle order."""
    s = words(server_seed, client_seed, nonce)
    stones = list(range(n))
    for i in range(m):
        j = i + uniform(n - i, s)
        stones[i], stones[j] = stones[j], stones[i]
    return stones[:m]


def verify(server_seed: str, published: str, client_seed: str, nonce: int, m: int, shown: list[int]) -> bool:
    """True if the revealed seed matches its commitment and reproduces the board shown."""
    return commitment(server_seed) == published and sorted(traps(server_seed, client_seed, nonce, m)) == sorted(shown)
