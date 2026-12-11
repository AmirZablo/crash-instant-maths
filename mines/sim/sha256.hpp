// SHA-256 (FIPS 180-4) and HMAC-SHA256, self-contained.
// Fast paths for the two fixed shapes the crash game needs:
//   * SHA-256 of a 32-byte message (the hash chain step): one compression;
//   * HMAC-SHA256 with a fixed 64-byte key and a 32-byte message: the key
//     blocks are compressed once (HmacKey), then two compressions per message.
#pragma once
#include <cstdint>
#include <cstring>
#if defined(__x86_64__) || defined(__i386__)
#include <cpuid.h>
#include <immintrin.h>
#define SHA_HAVE_X86 1
#endif
#include <string>
#include <vector>

namespace sha {

static const uint32_t K[64] = {
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};

static const uint32_t IV[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
                               0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};

struct State { uint32_t h[8]; };

static inline uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }

// Compress one 64-byte block into the state (portable C++).
static inline void compress_portable(State &s, const uint8_t *blk) {
    uint32_t w[64];
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)blk[4 * i] << 24 | (uint32_t)blk[4 * i + 1] << 16 |
               (uint32_t)blk[4 * i + 2] << 8 | (uint32_t)blk[4 * i + 3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = s.h[0], b = s.h[1], c = s.h[2], d = s.h[3], e = s.h[4], f = s.h[5], g = s.h[6], h = s.h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
        uint32_t ch = (e & f) ^ (~e & g);
        uint32_t t1 = h + S1 + ch + K[i] + w[i];
        uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
        uint32_t mj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = S0 + mj;
        h = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    s.h[0] += a; s.h[1] += b; s.h[2] += c; s.h[3] += d; s.h[4] += e; s.h[5] += f; s.h[6] += g; s.h[7] += h;
}

#ifdef SHA_HAVE_X86
// Compress one block with the x86 SHA extensions (SHA-NI). The state is kept
// as the ABEF / CDGH register pair the instructions expect; each group of four
// rounds uses one message vector W, and W[i+4] is built with msg1 / msg2.
__attribute__((target("sha,sse4.1,ssse3")))
static void compress_shani(State &s, const uint8_t *blk) {
    const __m128i MASK = _mm_set_epi64x(0x0c0d0e0f08090a0bULL, 0x0405060700010203ULL);
    __m128i tmp = _mm_loadu_si128((const __m128i *)&s.h[0]);
    __m128i st1 = _mm_loadu_si128((const __m128i *)&s.h[4]);
    tmp = _mm_shuffle_epi32(tmp, 0xB1);              // CDAB
    st1 = _mm_shuffle_epi32(st1, 0x1B);              // EFGH
    __m128i st0 = _mm_alignr_epi8(tmp, st1, 8);      // ABEF
    st1 = _mm_blend_epi16(st1, tmp, 0xF0);           // CDGH
    const __m128i abef = st0, cdgh = st1;
    __m128i w[4];
    for (int j = 0; j < 4; j++)
        w[j] = _mm_shuffle_epi8(_mm_loadu_si128((const __m128i *)(blk + 16 * j)), MASK);
    for (int i = 0; i < 16; i++) {
        __m128i msg = _mm_add_epi32(w[i & 3], _mm_loadu_si128((const __m128i *)&K[4 * i]));
        st1 = _mm_sha256rnds2_epu32(st1, st0, msg);
        msg = _mm_shuffle_epi32(msg, 0x0E);
        st0 = _mm_sha256rnds2_epu32(st0, st1, msg);
        if (i < 12) {   // W[i+4] from W[i], W[i+1], W[i+2], W[i+3]
            __m128i nw = _mm_sha256msg1_epu32(w[i & 3], w[(i + 1) & 3]);
            nw = _mm_add_epi32(nw, _mm_alignr_epi8(w[(i + 3) & 3], w[(i + 2) & 3], 4));
            w[i & 3] = _mm_sha256msg2_epu32(nw, w[(i + 3) & 3]);
        }
    }
    st0 = _mm_add_epi32(st0, abef);
    st1 = _mm_add_epi32(st1, cdgh);
    tmp = _mm_shuffle_epi32(st0, 0x1B);              // FEBA
    st1 = _mm_shuffle_epi32(st1, 0xB1);              // DCHG
    st0 = _mm_blend_epi16(tmp, st1, 0xF0);           // DCBA
    st1 = _mm_alignr_epi8(st1, tmp, 8);              // HGFE
    _mm_storeu_si128((__m128i *)&s.h[0], st0);
    _mm_storeu_si128((__m128i *)&s.h[4], st1);
}

static inline bool cpu_has_shani() {
    unsigned a, b, c, d;
    if (!__get_cpuid_count(7, 0, &a, &b, &c, &d)) return false;
    bool sha = b & (1u << 29);
    if (!__get_cpuid(1, &a, &b, &c, &d)) return false;
    return sha && (c & (1u << 19)) && (c & (1u << 9));   // SHA, SSE4.1, SSSE3
}
#endif

// Which compression to use: SHA-NI when the CPU has it, unless disabled.
inline bool &use_shani() {
#ifdef SHA_HAVE_X86
    static bool on = cpu_has_shani();
#else
    static bool on = false;
#endif
    return on;
}

static inline void compress(State &s, const uint8_t *blk) {
#ifdef SHA_HAVE_X86
    if (use_shani()) { compress_shani(s, blk); return; }
#endif
    compress_portable(s, blk);
}

static inline void init(State &s) { std::memcpy(s.h, IV, sizeof IV); }

static inline void store(const State &s, uint8_t *out) {
    for (int i = 0; i < 8; i++) {
        out[4 * i] = s.h[i] >> 24; out[4 * i + 1] = s.h[i] >> 16;
        out[4 * i + 2] = s.h[i] >> 8; out[4 * i + 3] = s.h[i];
    }
}

// Last block for a 32-byte message whose total hashed length is `total_bytes`.
static inline void final32(State &s, const uint8_t *msg32, uint64_t total_bytes, uint8_t *out) {
    uint8_t blk[64] = {0};
    std::memcpy(blk, msg32, 32);
    blk[32] = 0x80;
    uint64_t bits = total_bytes * 8;
    for (int i = 0; i < 8; i++) blk[63 - i] = (uint8_t)(bits >> (8 * i));
    compress(s, blk);
    store(s, out);
}

// SHA-256 of exactly 32 bytes.
static inline void hash32(const uint8_t *in, uint8_t *out) {
    State s; init(s);
    final32(s, in, 32, out);
}

// General SHA-256 (tests and seeding only).
static inline void hash(const uint8_t *data, size_t len, uint8_t *out) {
    State s; init(s);
    size_t i = 0;
    for (; i + 64 <= len; i += 64) compress(s, data + i);
    uint8_t blk[128] = {0};
    size_t rem = len - i;
    std::memcpy(blk, data + i, rem);
    blk[rem] = 0x80;
    size_t nb = (rem + 9 <= 64) ? 64 : 128;
    uint64_t bits = (uint64_t)len * 8;
    for (int j = 0; j < 8; j++) blk[nb - 1 - j] = (uint8_t)(bits >> (8 * j));
    compress(s, blk);
    if (nb == 128) compress(s, blk + 64);
    store(s, out);
}

// HMAC-SHA256 with a key of at most 64 bytes, precomputed.
struct HmacKey {
    State inner, outer;
    explicit HmacKey(const std::string &key) {
        uint8_t k[64] = {0};
        if (key.size() > 64) hash((const uint8_t *)key.data(), key.size(), k);
        else std::memcpy(k, key.data(), key.size());
        uint8_t ip[64], op[64];
        for (int i = 0; i < 64; i++) { ip[i] = k[i] ^ 0x36; op[i] = k[i] ^ 0x5c; }
        init(inner); compress(inner, ip);
        init(outer); compress(outer, op);
    }
    // HMAC of a 32-byte message: two compressions.
    inline void mac32(const uint8_t *msg32, uint8_t *out) const {
        State si = inner; uint8_t d[32];
        final32(si, msg32, 64 + 32, d);
        State so = outer;
        final32(so, d, 64 + 32, out);
    }
};

static inline std::string hex(const uint8_t *b, size_t n) {
    static const char *x = "0123456789abcdef";
    std::string s(2 * n, '0');
    for (size_t i = 0; i < n; i++) { s[2 * i] = x[b[i] >> 4]; s[2 * i + 1] = x[b[i] & 15]; }
    return s;
}

static inline bool unhex(const std::string &s, uint8_t *out, size_t n) {
    if (s.size() != 2 * n) return false;
    auto v = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < n; i++) {
        int hi = v(s[2 * i]), lo = v(s[2 * i + 1]);
        if (hi < 0 || lo < 0) return false;
        out[i] = (uint8_t)(hi << 4 | lo);
    }
    return true;
}

}  // namespace sha
