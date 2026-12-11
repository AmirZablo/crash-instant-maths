// Marathon Crash: Monte Carlo simulator of the crash point.
//
//   crash_sim run --rounds N [--threads T] [--rtp 97] [--cap 4219500]
//                 [--salt HEX] [--source chain|pcg] [--seed S] --out PREFIX
//       Simulates N rounds and writes PREFIX.bin (uint64 little-endian counts of
//       M = c for c = 100..cap, multiplier cents) and PREFIX.json (metadata).
//   crash_sim vectors [--rtp 97] [--cap 4219500] [--salt HEX]  < hashes.txt
//       For each 64-hex game hash on stdin prints: sha256(hash) k crash_cents.
//   Any command: --no-shani forces the portable SHA-256 (default: SHA-NI if the CPU has it).
//   crash_sim kvals [--rtp 97] [--cap 4219500]  < k.txt
//       For each decimal 52-bit k on stdin prints its crash point (multiplier cents).
//
// source=chain runs the real provably fair pipeline (crash/fair/chain.py):
// each thread walks its own SHA-256 chain, h <- SHA-256(h) on the raw 32 bytes,
// and each game's k is the top 52 bits of HMAC-SHA256(key = salt text, msg = h).
// source=pcg draws k as the top 52 bits of a PCG64 output instead (cross-check).
//
// The crash point uses the spec's double-precision formula. Do not compile with
// -ffast-math: the result must be the IEEE-754 correctly rounded division.
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#include "sha256.hpp"

#include "crash_common.hpp"

struct Args {
    std::string cmd, salt, source = "chain", out;
    uint64_t rounds = 0, seed = 1;
    int threads = (int)std::thread::hardware_concurrency(), p = 97;
    int64_t cap = 4219500;
};

static Args parse(int argc, char **argv) {
    Args a;
    if (argc < 2) { std::fprintf(stderr, "usage: crash_sim run|vectors [options]\n"); std::exit(2); }
    a.cmd = argv[1];
    a.salt = "000000000019d6689c085ae165831e934ff763ae46a2a6c172b3f1b60a8ce26f";
    for (int i = 2; i < argc; i++) {
        std::string k = argv[i];
        auto val = [&]() -> std::string {
            if (i + 1 >= argc) { std::fprintf(stderr, "missing value for %s\n", k.c_str()); std::exit(2); }
            return argv[++i];
        };
        if (k == "--rounds") a.rounds = std::stoull(val());
        else if (k == "--threads") a.threads = std::stoi(val());
        else if (k == "--rtp") a.p = std::stoi(val());
        else if (k == "--cap") a.cap = std::stoll(val());
        else if (k == "--salt") a.salt = val();
        else if (k == "--source") a.source = val();
        else if (k == "--seed") a.seed = std::stoull(val());
        else if (k == "--out") a.out = val();
        else if (k == "--no-shani") sha::use_shani() = false;
        else { std::fprintf(stderr, "unknown option %s\n", k.c_str()); std::exit(2); }
    }
    if (a.threads < 1) a.threads = 1;
    return a;
}

static int vectors(const Args &a) {
    sha::HmacKey key(a.salt);
    std::string line;
    while (std::getline(std::cin, line)) {
        if (line.empty()) continue;
        uint8_t h[32], nx[32], mac[32];
        if (!sha::unhex(line, h, 32)) { std::fprintf(stderr, "bad hash: %s\n", line.c_str()); return 1; }
        sha::hash32(h, nx);
        key.mac32(h, mac);
        uint64_t k = k_of_mac(mac);
        std::printf("%s %llu %lld\n", sha::hex(nx, 32).c_str(), (unsigned long long)k,
                    (long long)crash_cents(k, a.p, a.cap));
    }
    return 0;
}

static int kvals(const Args &a) {
    unsigned long long k;
    while (std::scanf("%llu", &k) == 1) std::printf("%lld\n", (long long)crash_cents(k, a.p, a.cap));
    return 0;
}

static void worker(const Args &a, int t, uint64_t n, std::vector<uint32_t> &hist) {
    const int64_t cap = a.cap;
    if (a.source == "pcg") {
        Pcg64 g(a.seed, (uint64_t)t);
        for (uint64_t i = 0; i < n; i++) hist[crash_cents(g.next() >> 12, a.p, cap) - 100]++;
        return;
    }
    sha::HmacKey key(a.salt);
    // Thread t's chain starts from SHA-256 of "marathon-sim:<seed>:<t>".
    std::string s = "marathon-sim:" + std::to_string(a.seed) + ":" + std::to_string(t);
    uint8_t h[32], mac[32];
    sha::hash((const uint8_t *)s.data(), s.size(), h);
    for (uint64_t i = 0; i < n; i++) {
        sha::hash32(h, h);
        key.mac32(h, mac);
        hist[crash_cents(k_of_mac(mac), a.p, cap) - 100]++;
    }
}

static int run(const Args &a) {
    if (a.rounds == 0 || a.out.empty()) { std::fprintf(stderr, "run needs --rounds and --out\n"); return 2; }
    if (a.source != "chain" && a.source != "pcg") { std::fprintf(stderr, "bad --source\n"); return 2; }
    const size_t nbins = (size_t)(a.cap - 99);
    const uint64_t per = a.rounds / a.threads, extra = a.rounds % a.threads;
    if (per + 1 >= 0xffffffffULL) { std::fprintf(stderr, "too many rounds per thread; add threads\n"); return 2; }
    std::vector<std::vector<uint32_t>> hs(a.threads, std::vector<uint32_t>(nbins, 0));
    auto t0 = std::chrono::steady_clock::now();
    std::vector<std::thread> pool;
    for (int t = 0; t < a.threads; t++)
        pool.emplace_back(worker, std::cref(a), t, per + (t < (int)extra ? 1 : 0), std::ref(hs[t]));
    for (auto &th : pool) th.join();
    double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();

    std::vector<uint64_t> tot(nbins, 0);
    for (auto &h : hs)
        for (size_t i = 0; i < nbins; i++) tot[i] += h[i];
    FILE *f = std::fopen((a.out + ".bin").c_str(), "wb");
    if (!f) { std::perror("open"); return 1; }
    std::fwrite(tot.data(), sizeof(uint64_t), nbins, f);   // little-endian on x86-64
    std::fclose(f);
    f = std::fopen((a.out + ".json").c_str(), "w");
    std::fprintf(f,
                 "{\"rounds\": %llu, \"rtp_percent\": %d, \"cap_cents\": %lld, \"source\": \"%s\", "
                 "\"salt\": \"%s\", \"seed\": %llu, \"threads\": %d, \"seconds\": %.3f, "
                 "\"first_cents\": 100, \"dtype\": \"<u8\", \"sha_ni\": %s}\n",
                 (unsigned long long)a.rounds, a.p, (long long)a.cap, a.source.c_str(), a.salt.c_str(),
                 (unsigned long long)a.seed, a.threads, secs, sha::use_shani() ? "true" : "false");
    std::fclose(f);
    std::printf("%s", a.source == "chain" ? (sha::use_shani() ? "[SHA-NI] " : "[portable SHA-256] ") : "");
    std::printf("%llu rounds (%s, RTP %d%%) in %.1f s: %.0f ns/round on %d threads -> %s.bin\n",
                (unsigned long long)a.rounds, a.source.c_str(), a.p, secs, 1e9 * secs / a.rounds * a.threads,
                a.threads, a.out.c_str());
    return 0;
}

int main(int argc, char **argv) {
    Args a = parse(argc, argv);
    if (a.cmd == "run") return run(a);
    if (a.cmd == "vectors") return vectors(a);
    if (a.cmd == "kvals") return kvals(a);
    std::fprintf(stderr, "unknown command %s\n", a.cmd.c_str());
    return 2;
}
