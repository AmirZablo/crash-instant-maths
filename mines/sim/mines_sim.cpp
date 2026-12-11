// Relic Mines simulator: the real provably-fair pipeline, many rounds, per-chamber counts.
//
// Round r uses nonce r and chamber m = 1 + r mod 24. Words come from
// HMAC-SHA256(server seed, "client:nonce:cursor") (8 big-endian 32-bit words per block),
// and the traps are a partial Fisher-Yates shuffle with Lemire's unbiased draw, exactly
// as mines/fair/board.py. The player steps on stones 0, 1, 2, ... in order (which stones
// are chosen does not matter), so a board survives k steps iff its smallest trap index
// is >= k. Output: counts[m][j] = rounds of chamber m whose smallest trap is j.
#include <atomic>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <thread>
#include <vector>
#include "sha256.hpp"

static const int N = 25;

struct Words {
    const sha::HmacKey &key;
    std::string prefix;              // "client:nonce:"
    uint64_t cursor = 0;
    uint8_t block[32];
    int i = 8;
    Words(const sha::HmacKey &k, const std::string &client, uint64_t nonce) : key(k) {
        prefix = client + ":" + std::to_string(nonce) + ":";
    }
    void refill() {
        std::string msg = prefix + std::to_string(cursor++);
        // HMAC of a short message (<= 55 bytes): one inner block after the key block
        uint8_t blk[64] = {0};
        std::memcpy(blk, msg.data(), msg.size());
        blk[msg.size()] = 0x80;
        uint64_t bits = (64 + msg.size()) * 8;
        for (int j = 0; j < 8; j++) blk[63 - j] = (uint8_t)(bits >> (8 * j));
        sha::State si = key.inner;
        sha::compress(si, blk);
        uint8_t d[32];
        sha::store(si, d);
        sha::State so = key.outer;
        sha::final32(so, d, 64 + 32, block);
        i = 0;
    }
    uint32_t next() {
        if (i == 8) refill();
        const uint8_t *b = block + 4 * i++;
        return (uint32_t)b[0] << 24 | (uint32_t)b[1] << 16 | (uint32_t)b[2] << 8 | b[3];
    }
};

static inline int uniform(uint32_t n, Words &w) {
    uint32_t threshold = (uint32_t)((1ULL << 32) % n);
    for (;;) {
        uint64_t prod = (uint64_t)w.next() * n;
        if ((uint32_t)prod >= threshold) return (int)(prod >> 32);
    }
}

int main(int argc, char **argv) {
    uint64_t rounds = 100000000ULL;
    std::string seed = "relic-mines-demo-server-seed", client = "demo-client", out = "../reports/mines_sim";
    for (int a = 1; a + 1 < argc; a += 2) {
        std::string k = argv[a];
        if (k == "--rounds") rounds = std::stoull(argv[a + 1]);
        else if (k == "--seed") seed = argv[a + 1];
        else if (k == "--client") client = argv[a + 1];
        else if (k == "--out") out = argv[a + 1];
    }
    sha::HmacKey key(seed);
    unsigned T = std::max(1u, std::thread::hardware_concurrency());
    std::vector<std::vector<uint64_t>> part(T, std::vector<uint64_t>(25 * 26, 0));
    std::vector<std::thread> th;
    for (unsigned t = 0; t < T; t++)
        th.emplace_back([&, t] {
            auto &c = part[t];
            for (uint64_t r = t; r < rounds; r += T) {
                int m = 1 + (int)(r % 24);
                Words w(key, client, r);
                int stones[N];
                for (int i = 0; i < N; i++) stones[i] = i;
                int lo = N;
                for (int i = 0; i < m; i++) {
                    int j = i + uniform(N - i, w);
                    std::swap(stones[i], stones[j]);
                    if (stones[i] < lo) lo = stones[i];
                }
                c[m * 26 + lo]++;
            }
        });
    for (auto &x : th) x.join();
    std::vector<uint64_t> tot(25 * 26, 0);
    for (auto &c : part) for (size_t i = 0; i < tot.size(); i++) tot[i] += c[i];
    std::ofstream f(out + ".json");
    f << "{\"rounds\": " << rounds << ", \"server_seed\": \"" << seed << "\", \"client_seed\": \"" << client
      << "\", \"sha_ni\": " << (sha::use_shani() ? "true" : "false") << ", \"counts\": {";
    for (int m = 1; m <= 24; m++) {
        f << (m > 1 ? ", " : "") << "\"" << m << "\": [";
        for (int j = 0; j <= N - m; j++) f << (j ? ", " : "") << tot[m * 26 + j];
        f << "]";
    }
    f << "}}\n";
    std::printf("%llu rounds written to %s.json\n", (unsigned long long)rounds, out.c_str());
}
