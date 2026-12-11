// Shared by the simulators: the spec's crash-point formula and PCG64.
#pragma once
#include <cmath>
#include <cstdint>

static const double TWO52 = 4503599627370496.0;  // 2^52

static inline int64_t crash_cents(uint64_t k, int p, int64_t cap) {
    double x = (double)k / TWO52;     // exact
    double q = (double)p / (1.0 - x); // one correctly rounded division
    int64_t m = (int64_t)std::floor(q);
    if (m < 100) m = 100;
    if (m > cap) m = cap;
    return m;
}

static inline uint64_t k_of_mac(const uint8_t *mac) {
    uint64_t v = 0;
    for (int i = 0; i < 8; i++) v = v << 8 | mac[i];
    return v >> 12;                   // top 52 bits = first 13 hex characters
}

// PCG64 (XSL-RR 128/64), the generator behind NumPy's PCG64.
struct Pcg64 {
    __uint128_t state, inc;
    static constexpr __uint128_t MULT =
        ((__uint128_t)0x2360ed051fc65da4ULL << 64) | 0x4385df649fccf645ULL;
    Pcg64(uint64_t seed, uint64_t stream) {
        state = 0;
        inc = ((__uint128_t)stream << 1) | 1;
        next();
        state += seed;
        next();
    }
    inline uint64_t next() {
        state = state * MULT + inc;
        uint64_t hi = (uint64_t)(state >> 64), lo = (uint64_t)state;
        unsigned rot = hi >> 58;
        uint64_t x = hi ^ lo;
        return (x >> rot) | (x << ((64 - rot) & 63));
    }
};

