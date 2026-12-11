"""Provably fair path: where the ball goes, fixed before the drop.

The same seed pattern as Relic Mines (server seed, client seed, nonce):

  * The operator picks a secret server seed and publishes SHA-256(server seed) first.
  * The player sets a client seed; the nonce counts the player's balls (each ball is its own bet,
    so several balls in the air have consecutive nonces).
  * digest = HMAC-SHA256(key = server seed, message = "client:nonce:0").
  * Row i (i = 0..n-1) uses bit i of the digest, most significant bit of byte 0 first:
    0 = left, 1 = right. The bucket is the number of rights, 0..n.
  * Each bit is exactly 1/2, so no draw method is needed and there is no bias to analyse;
    16 rows use 2 of the 32 bytes.
  * After the ball the server seed is revealed and anyone can recompute the path.
"""
from __future__ import annotations

import hashlib
import hmac


def commitment(server_seed: str) -> str:
    return hashlib.sha256(server_seed.encode()).hexdigest()


def path(server_seed: str, client_seed: str, nonce: int, rows: int) -> list[int]:
    """The left/right bits (0/1) of a ball, row by row."""
    if not 1 <= rows <= 256:
        raise ValueError("rows must lie in [1, 256]")
    mac = hmac.new(server_seed.encode(), f"{client_seed}:{nonce}:0".encode(), hashlib.sha256).digest()
    return [(mac[i // 8] >> (7 - i % 8)) & 1 for i in range(rows)]


def bucket(server_seed: str, client_seed: str, nonce: int, rows: int) -> int:
    return sum(path(server_seed, client_seed, nonce, rows))


def verify(server_seed: str, published: str, client_seed: str, nonce: int, rows: int, shown: int) -> bool:
    """True if the revealed seed matches its commitment and reproduces the bucket shown."""
    return commitment(server_seed) == published and bucket(server_seed, client_seed, nonce, rows) == shown
