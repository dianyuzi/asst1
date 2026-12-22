#!/usr/bin/env python3
"""Benchmark the CS149 Program 1 executable with Python 3.8+ (standard library).

From prog1_mandelbrot_threads, after make:
    python3 benchmark_mandelbrot.py --views 1 --threads 2 3 7 --repeats 1
    python3 benchmark_mandelbrot.py --repeats 5 --out results/block

Each raw row is one process. The C++ program prints the minimum of five
serial trials and the minimum of five threaded trials, then verifies its
last output. We summarize across processes. Images stay in a temp directory.
"""

import argparse
import csv
import hashlib
import itertools
import json
import platform
import random
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from statistics import median


def arguments():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path("./mandelbrot"),
                        help="path to the compiled executable")
    parser.add_argument("--views", type=int, nargs="+", choices=[1, 2], default=[1, 2])
    parser.add_argument("--threads", type=int, nargs="+", default=[1, 2, 3, 4, 5, 6, 7, 8, 16])
    parser.add_argument("--repeats", type=int, default=3, help="launches per configuration")
    parser.add_argument("--seed", type=int, default=149, help="shuffle seed for run order")
    parser.add_argument("--out", type=Path, default=Path("results"),
                        help="parent directory for a new timestamped run")
    args = parser.parse_args()
    args.exe = args.exe.resolve()
    if not args.exe.is_file():
        parser.error(f"Missing executable {args.exe}. Run make or specify --exe.")
    if args.repeats < 1 or any(t < 1 or t > 32 for t in args.threads):
        parser.error("Use positive repeats and thread counts from 1 to 32.")
    for values in (args.threads, args.views):
        if len(values) != len(set(values)):
            parser.error("List each thread count and view once. Use --repeats for repetitions.")
    return args


def parse_output(text, threads):
    """Accept only complete, verified output from the Program 1 driver."""
    serial = re.search(r"\[mandelbrot serial\]:\s*\[(\d+\.\d+)\]\s*ms", text)
    parallel = re.search(r"\[mandelbrot thread\]:\s*\[(\d+\.\d+)\]\s*ms", text)
    final = re.search(r"\(([\d.]+)x speedup from (\d+) threads?\)", text)
    if "Mismatch" in text or not (serial and parallel and final):
        raise ValueError("Verification failed or the expected timing output is missing")
    if int(final[2]) != threads:
        raise ValueError("Reported worker count differs from the request")
    s, p = float(serial[1]), float(parallel[1])
    if s <= 0 or p <= 0:
        raise ValueError("A time is zero or below the printed resolution")
    # Recompute from 3-decimal times instead of relying on the rounded 2-decimal speedup.
    return s, p, s / p, 100 * s / (p * threads)


def run_one(exe, view, threads, workdir, log):
    cmd = [str(exe), "--view", str(view), "--threads", str(threads)]
    result = subprocess.run(cmd, cwd=workdir, capture_output=True, text=True, timeout=300)
    log.write_text(result.stdout + "\n--- stderr ---\n" + result.stderr, encoding="utf-8")
    if result.returncode != 0:
        raise ValueError(f"Program exited with status {result.returncode}")
    return parse_output(result.stdout, threads)


def summarize(groups, path):
    """Use the median of paired speedups and the unscaled median absolute deviation."""
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["view", "threads", "valid_runs", "median_serial_ms",
                         "median_thread_ms", "mad_thread_ms", "median_speedup",
                         "mad_speedup", "median_efficiency_pct"])
        for (view, threads), samples in sorted(groups.items()):
            if not samples:
                continue
            serial, parallel, speed, efficiency = zip(*samples)
            p, x = median(parallel), median(speed)
            writer.writerow([view, threads, len(samples), f"{median(serial):.4f}",
                             f"{p:.4f}", f"{median(abs(t-p) for t in parallel):.4f}",
                             f"{x:.5f}", f"{median(abs(s-x) for s in speed):.5f}",
                             f"{median(efficiency):.3f}"])


def main():
    args = arguments()
    start = datetime.now(timezone.utc)
    out = args.out / start.strftime("%Y%m%dT%H%M%S_%fZ")
    out.mkdir(parents=True)
    print(f"Results: {out.resolve()}", flush=True)
    metadata = dict(vars(args), started_utc=start.isoformat(), platform=platform.platform(),
                    binary_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest(),
                    timing="One launch reports two minima of five internal trials each.")
    (out / "run.json").write_text(json.dumps(metadata, indent=2, default=str) + "\n",
                                  encoding="utf-8")
    groups = {case: [] for case in itertools.product(args.views, args.threads)}
    rng = random.Random(args.seed)
    total = len(groups) * args.repeats
    index = 0
    with tempfile.TemporaryDirectory() as workdir, (out / "raw.csv").open(
            "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["order", "repeat", "view", "threads", "serial_ms", "thread_ms",
                         "speedup", "efficiency_pct", "status", "log"])
        for repeat in range(1, args.repeats + 1):
            # Interleave configurations to reduce systematic bias from heat or clock drift.
            cases = list(groups)
            rng.shuffle(cases)
            for view, threads in cases:
                index += 1
                log = out / f"{index:04d}_v{view}_t{threads}_r{repeat}.log"
                prefix = [index, repeat, view, threads]
                print(f"[{index}/{total}] view={view} threads={threads}", end="  ", flush=True)
                try:
                    sample = run_one(args.exe, view, threads, workdir, log)
                except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                    with log.open("a", encoding="utf-8") as detail:
                        print(error, file=detail)
                    writer.writerow(prefix + ["", "", "", "", "failed", log.name])
                    file.flush()
                    print(f"FAILED: {error}. See {log}", file=sys.stderr)
                    return 1
                groups[view, threads].append(sample)
                writer.writerow(prefix + list(sample) + ["ok", log.name])
                file.flush()
                summarize(groups, out / "summary.csv")
                print(f"{sample[1]:.3f} ms  {sample[2]:.2f}x  {sample[3]:.1f}%", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
