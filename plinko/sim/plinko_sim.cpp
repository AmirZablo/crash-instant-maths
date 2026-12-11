// Hive Plinko simulator: the real provably-fair pipeline, many balls, per-row-count counts.
//
// Ball r uses nonce r and n = 8 + r mod 9 rows. The path is the first n bits of
// HMAC-SHA256(server seed, "client:nonce:0"), most significant bit of byte 0 first,
// exactly as plinko/fair/path.py; the bucket is the number of 1 bits.
// Output: counts[n][k] = balls with n rows in bucket k, and, for the 16-row balls, the
// count of every 16-bit path (65,536 cells), which tests the path itself, not just its sum.
#include <cstdio>
#include <cstring>
#include <fstream>
#include <string>
#include <thread>
#include <vector>
#include "sha256.hpp"

static void digest(const sha::HmacKey &key, const std::string &msg, uint8_t out[32]) {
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
    sha::final32(so, d, 64 + 32, out);
}

int main(int argc, char **argv) {
    uint64_t balls = 100000000ULL;
    std::string seed = "hive-plinko-demo-server-seed", client = "demo-client", out = "../reports/plinko_sim";
    for (int a = 1; a + 1 < argc; a += 2) {
        std::string k = argv[a];
        if (k == "--balls") balls = std::stoull(argv[a + 1]);
        else if (k == "--seed") seed = argv[a + 1];
        else if (k == "--client") client = argv[a + 1];
        else if (k == "--out") out = argv[a + 1];
    }
    sha::HmacKey key(seed);
    unsigned T = std::max(1u, std::thread::hardware_concurrency());
    std::vector<std::vector<uint64_t>> part(T, std::vector<uint64_t>(17 * 17, 0)), pat(T, std::vector<uint64_t>(65536, 0));
    std::vector<std::thread> th;
    for (unsigned t = 0; t < T; t++)
        th.emplace_back([&, t] {
            auto &c = part[t];
            auto &p = pat[t];
            uint8_t d[32];
            for (uint64_t r = t; r < balls; r += T) {
                int n = 8 + (int)(r % 9);
                digest(key, client + ":" + std::to_string(r) + ":0", d);
                uint32_t w = (uint32_t)d[0] << 8 | d[1];            // first 16 path bits
                int k = __builtin_popcount(w >> (16 - n));
                c[n * 17 + k]++;
                if (n == 16) p[w]++;
            }
        });
    for (auto &x : th) x.join();
    std::vector<uint64_t> tot(17 * 17, 0), ptot(65536, 0);
    for (unsigned t = 0; t < T; t++) {
        for (size_t i = 0; i < tot.size(); i++) tot[i] += part[t][i];
        for (size_t i = 0; i < ptot.size(); i++) ptot[i] += pat[t][i];
    }
    std::ofstream f(out + ".json");
    f << "{\"balls\": " << balls << ", \"server_seed\": \"" << seed << "\", \"client_seed\": \"" << client
      << "\", \"sha_ni\": " << (sha::use_shani() ? "true" : "false") << ", \"counts\": {";
    for (int n = 8; n <= 16; n++) {
        f << (n > 8 ? ", " : "") << "\"" << n << "\": [";
        for (int k = 0; k <= n; k++) f << (k ? ", " : "") << tot[n * 17 + k];
        f << "]";
    }
    f << "}, \"paths16\": [";
    for (int i = 0; i < 65536; i++) f << (i ? ", " : "") << ptot[i];
    f << "]}\n";
    std::printf("%llu balls written to %s.json\n", (unsigned long long)balls, out.c_str());
}
