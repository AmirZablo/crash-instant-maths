# Marathon Crash simulator. No -ffast-math: the crash point needs IEEE-754 division.
CXX      ?= g++
CXXFLAGS ?= -O3 -march=native -std=c++17 -Wall -Wextra -pthread -fno-fast-math
ROUNDS   ?= 1000000000
RTP      ?= 97
OUT      ?= ../reports

default: crash_sim exposure_sim

crash_sim: crash_sim.cpp sha256.hpp crash_common.hpp
	$(CXX) $(CXXFLAGS) -o $@ crash_sim.cpp

exposure_sim: exposure_sim.cpp crash_common.hpp
	$(CXX) $(CXXFLAGS) -o $@ exposure_sim.cpp

all: crash_sim exposure_sim

# Main run: the real hash pipeline; cross-check: PCG64 draws.
run: crash_sim
	mkdir -p $(OUT)
	./crash_sim run --rounds $(ROUNDS) --rtp $(RTP) --source chain --out $(OUT)/sim_chain_$(RTP)
	./crash_sim run --rounds $(ROUNDS) --rtp $(RTP) --source pcg --out $(OUT)/sim_pcg_$(RTP)

# All RTP versions, real hash pipeline.
run-all: crash_sim
	mkdir -p $(OUT)
	for p in 95 96 97 98 99; do ./crash_sim run --rounds $(ROUNDS) --rtp $$p --source chain --out $(OUT)/sim_chain_$$p; done

clean:
	rm -f crash_sim exposure_sim

.PHONY: all run run-all clean
