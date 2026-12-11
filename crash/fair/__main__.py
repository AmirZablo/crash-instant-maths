"""Provably fair tools.

  python -m crash.fair verify <game_hash_hex> [--salt S] [--rtp 97] [--terminal T] [--max-steps N]
      Crash point of a game; with --terminal, also its game number (steps to T).
  python -m crash.fair next <game_hash_hex> [--count 10] [--salt S] [--rtp 97]
      Crash points of the games BEFORE this one (each is SHA-256 of the next).
  python -m crash.fair generate --seed-hex HEX --n N [--anchor-every K] [--out file.json]
      Generate a chain: terminating hash and anchor hashes (the seed stays secret).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from crash.maths.config import DEFAULT_PATH, load_config

from .chain import crash_of, generate, k_of, sha256, walk_to


def _salt(a) -> str:
    return a.salt or json.loads(Path(DEFAULT_PATH).read_text())["demo_salt"]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m crash.fair")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("verify", "next"):
        s = sub.add_parser(name)
        s.add_argument("game_hash")
        s.add_argument("--salt", default=None)
        s.add_argument("--rtp", type=int, default=None)
        if name == "verify":
            s.add_argument("--terminal", default=None)
            s.add_argument("--max-steps", type=int, default=10_000_000)
        else:
            s.add_argument("--count", type=int, default=10)
    g = sub.add_parser("generate")
    g.add_argument("--seed-hex", required=True)
    g.add_argument("--n", type=int, required=True)
    g.add_argument("--anchor-every", type=int, default=0)
    g.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    if a.cmd == "generate":
        term, anchors = generate(bytes.fromhex(a.seed_hex), a.n, a.anchor_every)
        res = {"n": a.n, "terminating_hash": term.hex(),
               "anchors": {str(k): v.hex() for k, v in sorted(anchors.items())}}
        text = json.dumps(res, indent=1)
        if a.out:
            Path(a.out).write_text(text)
        print(text if not a.out else f"terminating hash {term.hex()}  (written {a.out})")
        return 0

    cfg = load_config(rtp=a.rtp)
    salt = _salt(a)
    h = bytes.fromhex(a.game_hash)
    if a.cmd == "verify":
        m = crash_of(h, salt, cfg.p, cfg.cap)
        print(f"game hash   {h.hex()}\nsalt        {salt}\nRTP         {cfg.p}%\n"
              f"k (52 bits) {k_of(h, salt)}\ncrash point {m / 100:.2f}x  ({m / 100:,.2f} m)")
        if a.terminal:
            n = walk_to(h, bytes.fromhex(a.terminal), a.max_steps)
            print("in chain    " + (f"yes: game {n:,}" if n else f"NOT within {a.max_steps:,} steps"))
            return 0 if n else 1
        return 0
    for _ in range(a.count):
        h = sha256(h)
        print(f"{h.hex()}  {crash_of(h, salt, cfg.p, cfg.cap) / 100:>10.2f}x")
    return 0


if __name__ == "__main__":
    sys.exit(main())
