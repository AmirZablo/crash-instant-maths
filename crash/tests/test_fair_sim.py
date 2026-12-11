"""Provably fair chain, and the C++ simulator against the Python reference."""
from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from crash.fair.__main__ import main as fair_main
from crash.fair.chain import crash_of, game_hashes, generate, k_of, sha256, walk_to
from crash.maths.crashpoint import crash_float

SALT = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f"
SIM_DIR = Path(__file__).resolve().parent.parent / "sim"
CAP = 4219500


# ---------------------------------------------------------------- chain
def test_chain_links_and_terminating_hash():
    seed = b"secret seed"
    hs = game_hashes(seed, 50)
    term, anchors = generate(seed, 50, anchor_every=10)
    assert sha256(hs[0]) == term                      # T = SHA-256(game 1)
    for i in range(49):
        assert sha256(hs[i + 1]) == hs[i]             # each game hash is SHA-256 of the next
    assert all(anchors[g] == hs[g - 1] for g in anchors) and set(anchors) == {1, 10, 20, 30, 40, 50}
    assert walk_to(hs[36], term, 100) == 37           # steps to T = game number
    assert walk_to(hs[36], term, 10) is None


def test_crash_matches_bustabit_formula_at_99():
    """With p = 99 and no cap this is Bustabit's gameResult: max(1, floor(99/(1 - r/2^52))/100)."""
    for i in range(2000):
        h = hashlib.sha256(str(i).encode()).digest()
        mac = hmac.new(SALT.encode(), h, hashlib.sha256).hexdigest()
        r = int(mac[:13], 16)
        bustabit = max(1.0, int(99 / (1 - r / 2 ** 52)) / 100)
        assert crash_of(h, SALT, 99, 1 << 40) / 100 == bustabit


def test_k_is_top_52_bits_of_hmac():
    h = sha256(b"x")
    mac = hmac.new(SALT.encode(), h, hashlib.sha256).digest()
    assert k_of(h, SALT) == int.from_bytes(mac[:8], "big") >> 12


def test_verifier_cli(capsys):
    hs = game_hashes(b"cli", 5)
    term, _ = generate(b"cli", 5)
    assert fair_main(["verify", hs[2].hex(), "--salt", SALT, "--terminal", term.hex(), "--max-steps", "10"]) == 0
    out = capsys.readouterr().out
    assert "game 3" in out and f"{crash_of(hs[2], SALT, 97, CAP) / 100:.2f}x" in out


# ---------------------------------------------------------------- C++ simulator
@pytest.fixture(scope="module")
def sim():
    if shutil.which("g++") is None or shutil.which("make") is None:
        pytest.skip("no C++ toolchain")
    subprocess.run(["make", "-s", "crash_sim"], cwd=SIM_DIR, check=True)
    return SIM_DIR / "crash_sim"


@pytest.mark.parametrize("p", [95, 97, 99])
@pytest.mark.parametrize("flags", [[], ["--no-shani"]], ids=["sha-ni-if-available", "portable"])
def test_cpp_vectors_equal_python(sim, p, flags):
    hs = [hashlib.sha256(str(i).encode()).digest() for i in range(3000)]
    # include hashes whose k lands exactly where the double formula rounds up a cent
    out = subprocess.run([str(sim), "vectors", "--rtp", str(p), "--salt", SALT] + flags,
                         input="\n".join(h.hex() for h in hs), capture_output=True, text=True, check=True)
    for h, line in zip(hs, out.stdout.splitlines()):
        nxt, k, m = line.split()
        assert nxt == sha256(h).hex()
        assert int(k) == k_of(h, SALT)
        assert int(m) == crash_of(h, SALT, p, CAP)


@pytest.mark.parametrize("p", [95, 97, 99])
def test_cpp_formula_on_boundary_k(sim, p):
    """Every k where the double formula rounds up one cent (and its neighbours):
    the compiled C++ must give the same crash point as Python's IEEE arithmetic."""
    from crash.maths.distribution import CrashDistribution, float_vs_exact
    d = CrashDistribution(p, 52, CAP)
    ks = []
    for c in float_vs_exact(p, 52, CAP)["cents_where_differs"]:
        k = (1 << 52) - d.N(c)
        ks += [k - 1, k, k + 1]
    ks += [0, 1, (1 << 52) - 1]
    out = subprocess.run([str(sim), "kvals", "--rtp", str(p)], input="\n".join(map(str, ks)),
                         capture_output=True, text=True, check=True).stdout.split()
    assert [int(m) for m in out] == [crash_float(k, p, 52, CAP) for k in ks]


@pytest.mark.parametrize("source,rounds", [("chain", 400_000), ("pcg", 2_000_000)])
def test_small_simulation_passes_verification(sim, tmp_path, source, rounds):
    from crash.sim.verify import verify
    prefix = str(tmp_path / f"s_{source}")
    subprocess.run([str(sim), "run", "--rounds", str(rounds), "--source", source, "--seed", "7",
                    "--threads", "4", "--out", prefix], check=True, capture_output=True)
    meta = json.loads(Path(prefix + ".json").read_text())
    assert meta["rounds"] == rounds
    res = verify(prefix, quiet=True)
    assert res["verdict"] == "PASS", res
