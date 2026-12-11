// Marathon Crash: operator exposure simulator.
//
//   exposure_sim --types FILE --lambda L --R CENTS --paths P --days D
//                [--rounds-per-day N] [--rtp 97] [--cap 4219500] [--threads T] [--seed S] [--bonus] --out PREFIX
//
// Simulates P independent operator histories of D days. Each round: N ~ Poisson(L)
// players, each an independent draw (alias method) from the player-type file
// written by crash/sim/exposure_verify.py (int64 bet cents, int64 effective target
// cents, float64 probability, per type); the crash point from PCG64 through the
// spec formula; payouts by the rules, including the round limit R (everyone still
// in is cashed out at m_R, the largest multiplier with potential payout <= R).
// With --bonus the type file has two more fields per type (int64 training-block bonus
// cents, float64 probability that a success completes a block): every player whose
// own target is reached pays the bonus with that probability (steady-state model of
// players keeping a constant target; the bonus is not a cash-out, so R does not cap it).
//
// Writes PREFIX_days.bin   (float64 operator profit per day, euros, path-major),
//        PREFIX_minima.bin (float64 lowest running profit of each path, euros),
//        PREFIX.json       (totals: rounds, stake, payout, R triggers, payout moments).
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <thread>
#include <vector>

#include "crash_common.hpp"

struct Types {
    std::vector<int64_t> bet, target, bonus;
    std::vector<double> bonus_p;
    std::vector<double> prob_alias;
    std::vector<uint32_t> alias;
};

static Types load_types(const std::string &path, bool with_bonus) {
    FILE *f = std::fopen(path.c_str(), "rb");
    if (!f) { std::perror(path.c_str()); std::exit(1); }
    std::vector<int64_t> b, t, bo; std::vector<double> p, bp;
    int64_t bb, tt, bon = 0; double pp, bpp = 0;
    while (std::fread(&bb, 8, 1, f) == 1 && std::fread(&tt, 8, 1, f) == 1 && std::fread(&pp, 8, 1, f) == 1) {
        if (with_bonus && (std::fread(&bon, 8, 1, f) != 1 || std::fread(&bpp, 8, 1, f) != 1)) break;
        b.push_back(bb); t.push_back(tt); p.push_back(pp); bo.push_back(bon); bp.push_back(bpp);
    }
    std::fclose(f);
    // Walker / Vose alias table
    size_t n = p.size();
    double s = 0; for (double x : p) s += x;
    std::vector<double> q(n); for (size_t i = 0; i < n; i++) q[i] = p[i] * n / s;
    std::vector<uint32_t> small, large, alias(n, 0);
    for (size_t i = 0; i < n; i++) (q[i] < 1 ? small : large).push_back((uint32_t)i);
    while (!small.empty() && !large.empty()) {
        uint32_t a = small.back(); small.pop_back();
        uint32_t g = large.back();
        alias[a] = g;
        q[g] -= 1 - q[a];
        if (q[g] < 1) { large.pop_back(); small.push_back(g); }
    }
    for (uint32_t i : large) q[i] = 1;
    for (uint32_t i : small) q[i] = 1;
    return Types{b, t, bo, bp, q, alias};
}

struct Rng {           // URBG wrapper so <random>'s Poisson can use PCG64
    Pcg64 g;
    using result_type = uint64_t;
    static constexpr uint64_t min() { return 0; }
    static constexpr uint64_t max() { return ~0ULL; }
    uint64_t operator()() { return g.next(); }
    double uniform() { return (g.next() >> 11) * 0x1.0p-53; }
};

struct Totals {
    uint64_t rounds = 0, triggers = 0;
    double stake = 0, payout = 0, profit_sq = 0;
};

struct Args {
    std::string types, out;
    double lambda = 500, rounds_per_day = 3185;
    int64_t R = 25000000, cap = 4219500;
    int paths = 100, days = 365, threads = (int)std::thread::hardware_concurrency(), p = 97;
    uint64_t seed = 1;
    bool bonus = false;
};

static void worker(const Args &a, const Types &T, int first, int last, std::vector<double> &days,
                   std::vector<double> &minima, Totals &tot) {
    const size_t nt = T.bet.size();
    std::vector<int64_t> pb, pt;
    std::vector<uint32_t> order, pj;
    for (int path = first; path < last; path++) {
        Rng rng{Pcg64(a.seed, (uint64_t)path + 1)};
        std::poisson_distribution<int> pois(a.lambda);
        double run = 0, mn = 0, acc_rounds = 0;
        int day = 0;
        double day_profit = 0;
        uint64_t rounds_done = 0;
        while (day < a.days) {
            int n = pois(rng);
            pb.resize(n); pt.resize(n); pj.resize(n);
            int64_t stake = 0, potmax = 0;
            for (int i = 0; i < n; i++) {
                double u = rng.uniform() * nt;
                size_t j = (size_t)u;
                if (j >= nt) j = nt - 1;
                if (u - j >= T.prob_alias[j]) j = T.alias[j];
                pb[i] = T.bet[j]; pt[i] = T.target[j]; pj[i] = (uint32_t)j;
                stake += pb[i]; potmax += pb[i] * pt[i] / 100;
            }
            int64_t M = crash_cents(rng.g.next() >> 12, a.p, a.cap);
            int64_t pay = 0;
            bool trig = false;
            if (a.R > 0 && potmax > a.R) {
                order.resize(n);
                for (int i = 0; i < n; i++) order[i] = i;
                std::sort(order.begin(), order.end(), [&](uint32_t x, uint32_t y) { return pt[x] < pt[y]; });
                int64_t paid = 0, running = stake, mR = -1, forced = 0;
                for (int i = 0; i < n;) {
                    int64_t u = pt[order[i]];
                    if (paid + u * running / 100 > a.R) {          // P(u) > R: m_R is before u
                        mR = std::max<int64_t>(100, (a.R - paid) * 100 / running);
                        forced = paid + mR * running / 100;
                        break;
                    }
                    int64_t gs = 0;
                    for (; i < n && pt[order[i]] == u; i++) gs += pb[order[i]];
                    paid += gs * u / 100; running -= gs;
                }
                if (mR >= 0 && M >= mR) { pay = forced; trig = true; }
                else for (int i = 0; i < n; i++) if (pt[i] <= M) pay += pb[i] * pt[i] / 100;
            } else {
                for (int i = 0; i < n; i++) if (pt[i] <= M) pay += pb[i] * pt[i] / 100;
            }
            if (a.bonus)                                    // training block: independent coin per success
                for (int i = 0; i < n; i++)
                    if (pt[i] <= M && T.bonus_p[pj[i]] > 0 && rng.uniform() < T.bonus_p[pj[i]]) pay += T.bonus[pj[i]];
            double prof = (stake - pay) / 100.0;
            tot.rounds++; tot.triggers += trig; tot.stake += stake / 100.0; tot.payout += pay / 100.0;
            tot.profit_sq += prof * prof;
            run += prof; if (run < mn) mn = run;
            day_profit += prof;
            rounds_done++;
            acc_rounds += 1;
            if (acc_rounds >= a.rounds_per_day) {          // fractional rounds/day: carry the remainder
                acc_rounds -= a.rounds_per_day;
                days[(size_t)path * a.days + day] = day_profit;
                day_profit = 0; day++;
            }
        }
        minima[path] = mn;
    }
}

int main(int argc, char **argv) {
    Args a;
    for (int i = 1; i < argc; i++) {
        std::string k = argv[i];
        auto val = [&]() -> std::string {
            if (i + 1 >= argc) { std::fprintf(stderr, "missing value for %s\n", k.c_str()); std::exit(2); }
            return argv[++i];
        };
        if (k == "--types") a.types = val();
        else if (k == "--lambda") a.lambda = std::stod(val());
        else if (k == "--R") a.R = std::stoll(val());
        else if (k == "--paths") a.paths = std::stoi(val());
        else if (k == "--days") a.days = std::stoi(val());
        else if (k == "--rounds-per-day") a.rounds_per_day = std::stod(val());
        else if (k == "--rtp") a.p = std::stoi(val());
        else if (k == "--cap") a.cap = std::stoll(val());
        else if (k == "--threads") a.threads = std::stoi(val());
        else if (k == "--seed") a.seed = std::stoull(val());
        else if (k == "--out") a.out = val();
        else if (k == "--bonus") a.bonus = true;
        else { std::fprintf(stderr, "unknown option %s\n", k.c_str()); return 2; }
    }
    if (a.types.empty() || a.out.empty()) { std::fprintf(stderr, "need --types and --out\n"); return 2; }
    Types T = load_types(a.types, a.bonus);
    std::vector<double> days((size_t)a.paths * a.days), minima(a.paths);
    int th = std::max(1, std::min(a.threads, a.paths));
    std::vector<Totals> tots(th);
    auto t0 = std::chrono::steady_clock::now();
    std::vector<std::thread> pool;
    for (int t = 0; t < th; t++) {
        int f = (int)((int64_t)a.paths * t / th), l = (int)((int64_t)a.paths * (t + 1) / th);
        pool.emplace_back(worker, std::cref(a), std::cref(T), f, l, std::ref(days), std::ref(minima), std::ref(tots[t]));
    }
    for (auto &x : pool) x.join();
    double secs = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    Totals tot;
    for (auto &x : tots) {
        tot.rounds += x.rounds; tot.triggers += x.triggers; tot.stake += x.stake;
        tot.payout += x.payout; tot.profit_sq += x.profit_sq;
    }
    FILE *f = std::fopen((a.out + "_days.bin").c_str(), "wb");
    std::fwrite(days.data(), 8, days.size(), f); std::fclose(f);
    f = std::fopen((a.out + "_minima.bin").c_str(), "wb");
    std::fwrite(minima.data(), 8, minima.size(), f); std::fclose(f);
    f = std::fopen((a.out + ".json").c_str(), "w");
    std::fprintf(f, "{\"types\": \"%s\", \"lambda\": %.6g, \"R_cents\": %lld, \"paths\": %d, \"days\": %d, "
                    "\"rounds_per_day\": %.6f, \"rtp_percent\": %d, \"cap_cents\": %lld, \"seed\": %llu, "
                    "\"rounds\": %llu, \"triggers\": %llu, \"stake_eur\": %.2f, \"payout_eur\": %.2f, "
                    "\"profit_sq_eur2\": %.6e, \"seconds\": %.2f}\n",
                 a.types.c_str(), a.lambda, (long long)a.R, a.paths, a.days, a.rounds_per_day, a.p,
                 (long long)a.cap, (unsigned long long)a.seed, (unsigned long long)tot.rounds,
                 (unsigned long long)tot.triggers, tot.stake, tot.payout, tot.profit_sq, secs);
    std::fclose(f);
    std::printf("%llu rounds (%d paths x %d days, lambda %.0f) in %.1f s; RTP %.5f; R triggers %llu\n",
                (unsigned long long)tot.rounds, a.paths, a.days, a.lambda, secs, tot.payout / tot.stake,
                (unsigned long long)tot.triggers);
    return 0;
}
