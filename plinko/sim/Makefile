# Hive Plinko simulator.
CXX      ?= g++
CXXFLAGS ?= -O3 -march=native -std=c++17 -Wall -Wextra -pthread
BALLS    ?= 1000000000
OUT      ?= ../reports

plinko_sim: plinko_sim.cpp sha256.hpp
	$(CXX) $(CXXFLAGS) -o $@ plinko_sim.cpp

run: plinko_sim
	mkdir -p $(OUT)
	./plinko_sim --balls $(BALLS) --out $(OUT)/plinko_sim

clean:
	rm -f plinko_sim

.PHONY: run clean
