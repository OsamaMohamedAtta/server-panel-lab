#!/usr/bin/env python3
"""Summarize docker stats samples for a time window: python3 stats_window.py stats.csv HH:MM:SS HH:MM:SS"""
import csv, re, sys
f, t0, t1 = sys.argv[1:4]
def mib(s):
    v, u = re.match(r"([\d.]+)\s*([KMG]i?B)", s).groups(); v = float(v)
    return v / 1024 if u.startswith("K") else v * 1024 if u.startswith("G") else v
def net_mb(s):
    v, u = re.match(r"([\d.]+)\s*([kMG]?B)", s).groups(); v = float(v)
    return {"B": v / 1e6, "kB": v / 1e3, "MB": v, "GB": v * 1e3}[u]
rows = {}
for t, name, cpu, mem, net, pids in csv.reader(open(f)):
    if t0 <= t <= t1:
        rx, tx = net.split(" / ")
        rows.setdefault(name, []).append((t, float(cpu.rstrip("%")), mib(mem.split(" / ")[0]), net_mb(rx), net_mb(tx)))
print(f"window {t0}-{t1}")
print(f"{'container':16s} {'samples':>7s} {'CPU avg%':>9s} {'CPU max%':>9s} {'RAM max MiB':>12s} {'net rx MB':>10s} {'net tx MB':>10s}")
for n, r in sorted(rows.items()):
    cpus = [x[1] for x in r]
    print(f"{n:16s} {len(r):7d} {sum(cpus)/len(cpus):9.1f} {max(cpus):9.1f} {max(x[2] for x in r):12.0f} {r[-1][3]-r[0][3]:10.1f} {r[-1][4]-r[0][4]:10.1f}")
