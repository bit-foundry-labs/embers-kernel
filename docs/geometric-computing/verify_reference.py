"""Independent, fixed-size arithmetic check for D0. No simulator or kernel imports."""

import csv
from itertools import combinations
from pathlib import Path

NODES = range(16)
HEADER = "graph,failure,u,v,diameter,hop_sum,peak_directed_load,cut,mask,wire"


def deltas(a, b):
    return abs(a // 4 - b // 4), abs(a % 4 - b % 4)


def adjacent(graph, a, b):
    if graph == "T":
        return sum(min(d, 4 - d) for d in deltas(a, b)) == 1
    gap = abs(a - b)
    return min(gap, 16 - gap) in (1, int(graph))


def cut_and_witness(edges):
    def candidate(tail):
        side = {0, *tail}
        crossing = sum((a in side) != (b in side) for a, b in edges)
        return crossing, sum(1 << node for node in side)

    return min(candidate(tail) for tail in combinations(range(1, 16), 7))


def route(edges):
    # Floyd-Warshall, independent of the source BFS used to make the fixture.
    distance = [[0 if a == b else 16 for b in NODES] for a in NODES]
    for a, b in edges:
        distance[a][b] = distance[b][a] = 1
    for mid in NODES:
        for a in NODES:
            for b in NODES:
                via = distance[a][mid] + distance[mid][b]
                distance[a][b] = min(distance[a][b], via)
    diameter = max(map(max, distance))
    if diameter == 16:
        raise ValueError("disconnected D0 graph")

    # Accumulate demand up each destination tree, then across destinations.
    traffic = {}
    for dest in NODES:
        load = [1] * 16
        for a in sorted(NODES, key=lambda node: -distance[node][dest]):
            if a == dest:
                continue
            b = next(v for v in NODES if distance[a][v] == 1
                     and distance[v][dest] + 1 == distance[a][dest])
            load[b] += load[a]
            traffic[a, b] = traffic.get((a, b), 0) + load[a]
        if load[dest] != 16:  # Includes destination's zero-hop unit.
            raise ValueError("lost demand")
    hops = sum(map(sum, distance))
    if hops != sum(traffic.values()):
        raise ValueError("hop accounting mismatch")
    return diameter, hops, max(traffic.values())


def expected():
    yield HEADER.split(",")
    for graph in "T234567":
        edges = [(a, b) for a, b in combinations(NODES, 2) if adjacent(graph, a, b)]
        if len(edges) != 32 or any(sum(v in e for e in edges) != 4 for v in NODES):
            raise ValueError("invalid graph")
        wire = sum(sum(deltas(a, b)) for a, b in edges)
        for failure in range(-1, 32):
            remaining = edges.copy()
            failed = remaining.pop(failure) if failure >= 0 else (-1, -1)
            extra = (*cut_and_witness(edges), wire) if failure < 0 else ("", "", "")
            yield list(map(str, (graph, failure, *failed, *route(remaining), *extra)))


def check(rows):
    for line, wanted in enumerate(expected(), 1):
        if next(rows, None) != wanted:
            raise ValueError(f"D0 mismatch at line {line}, expected {wanted}")
    if next(rows, None) is not None:
        raise ValueError("unexpected trailing record")


if __name__ == "__main__":
    with Path(__file__).with_name("reference.csv").open(encoding="ascii", newline="") as source:
        check(csv.reader(source))
    print("D0 verified: 7 intact graphs and 224 single-link failures")
