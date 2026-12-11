# Relic Mines simulator.
CXX      ?= g++
CXXFLAGS ?= -O3 -march=native -std=c++17 -Wall -Wextra -pthread
ROUNDS   ?= 1000000000
OUT      ?= ../reports

mines_sim: mines_sim.cpp sha256.hpp
	$(CXX) $(CXXFLAGS) -o $@ mines_sim.cpp

run: mines_sim
	mkdir -p $(OUT)
	./mines_sim --rounds $(ROUNDS) --out $(OUT)/mines_sim

clean:
	rm -f mines_sim

.PHONY: run clean
