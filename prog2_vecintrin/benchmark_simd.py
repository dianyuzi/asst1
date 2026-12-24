#!/usr/bin/env python3
"""CS149 A1 Program 2 | benchmark clampedExpVector in isolated builds.

From prog2_vecintrin, with Python 3.9+, Matplotlib and a C++17 compiler:
  python3 benchmark_simd.py run baseline
  python3 benchmark_simd.py run v1 --baseline baseline
  python3 benchmark_simd.py compare baseline v1 v2

Use --ref COMMIT on 'run' to read a local Git revision without switching branches.
Only benchmark trusted C++ sources. No working files are changed. Results go to
results/simd/<label>. Choose a fresh label for each run. 'compare' needs just the
saved CSVs. Scalar C++ work, including std::max_element, is invisible to the logger.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone

FILES = ("main.cpp", "CS149intrin.cpp", "CS149intrin.h", "logger.cpp", "logger.h")
WIDTHS = (2, 4, 8, 16)
COLORS = ["#b94c1d", "#00796e", "#4863b1", "#8b4f91", "#8c6a18", "#374955"]

# A tiny adapter, compiled only in the temporary directory. Use the student's
# actual initializer, reference, kernel, checker and logger. Isolate the required
# kernel so neither absVector nor the optional array sum can affect the numbers.
DRIVER = r"""
#define main cs149_original_main
#include "main.cpp"
#undef main
#include <cstdio>
#include <cstdlib>
#include <cmath>
#include <vector>
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    const int n = std::atoi(argv[1]), size = n + VECTOR_WIDTH;
    std::vector<float> x(size), out(size), gold(size);
    std::vector<int> e(size);
    initValue(x.data(), e.data(), out.data(), gold.data(), n);
    // Fingerprint even the padding and the reference for like-for-like comparisons.
    clampedExpSerial(x.data(), e.data(), gold.data(), n);
    FILE *f = std::fopen("case.bin", "wb");
    if (!f || std::fwrite(x.data(), sizeof(float), size, f) != size ||
        std::fwrite(e.data(), sizeof(int), size, f) != size ||
        std::fwrite(gold.data(), sizeof(float), size, f) != size ||
        std::fclose(f)) return 2;
    clampedExpVector(x.data(), e.data(), out.data(), n);
    if (!verifyResult(x.data(), e.data(), out.data(), gold.data(), n)) return 3;
    for (int i=0; i<size; ++i) {
        if (!std::isfinite(out[i]) || std::fabs(out[i]-gold[i]) > 1e-5f ||
            (i >= n && out[i] != gold[i])) {
            std::fprintf(stderr, "Unexpected output at index %d\n", i);
            return 4;
        }
    }
    CS149Logger.printLog();
    CS149Logger.printStats();
    return 0;
}
"""


def command(argv, cwd):
    p = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    if p.returncode:
        raise RuntimeError(f"{' '.join(argv)} failed ({p.returncode})\n"
                           f"{p.stdout[:600]}\n{p.stderr[-1500:]}")
    return p.stdout


def sources(folder, ref):
    """Snapshot the same five files for every width, including uncommitted edits."""
    def git(*args):
        return command(["git", *args], folder).strip()
    if ref:
        sha = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
        prefix = git("rev-parse", "--show-prefix")
        return sha, {f: command(["git", "show", sha + ":" + prefix + f], folder)
                     for f in FILES}
    return "working tree", {f: (folder / f).read_text(encoding="utf-8") for f in FILES}


def build(src, width, compiler, work):
    for filename, code in src.items():
        if filename == "CS149intrin.h":
            code, count = re.subn(r"(?m)^[ \t]*#define[ \t]+VECTOR_WIDTH[ \t]+\d+\b",
                                  f"#define VECTOR_WIDTH {width}", code)
            if count != 1:
                raise ValueError("Expected one numeric VECTOR_WIDTH definition")
        (work / filename).write_text(code, encoding="utf-8")
    (work / "driver.cpp").write_text(DRIVER, encoding="utf-8")
    command(compiler + ["driver.cpp", "CS149intrin.cpp", "logger.cpp", "-o", "probe"], work)


def measure(work, width, n, save_log=None):
    log = command([str(work / "probe"), str(n)], work)
    if save_log:
        save_log.write_text(log, encoding="utf-8")

    # Read exact mask bits. The printed percentage has only one decimal place.
    counts, active = Counter(), Counter()
    for opcode, lanes in re.findall(r"(?m)^\s*(\w+)\s*\|\s*([*_]+)[ \t]*$", log):
        if len(lanes) != width:
            raise ValueError("Trace width mismatch")
        counts[opcode] += 1
        active[opcode] += lanes.count("*")

    def stat(label):
        match = re.search(re.escape(label) + r":\s*(\d+)", log)
        if not match:
            raise ValueError(f"Missing simulator statistic: {label}")
        return int(match[1])

    instructions = sum(counts.values())
    total = instructions * width
    used = sum(active.values())
    if not instructions or (width, instructions, used, total) != (
            stat("Vector Width"), stat("Total Vector Instructions"),
            stat("Utilized Vector Lanes"), stat("Total Vector Lanes")):
        raise ValueError("Instruction trace and simulator statistics disagree")
    case = hashlib.sha256((work / "case.bin").read_bytes()).hexdigest()
    row = dict(n=n, width=width, instructions=instructions, active_lanes=used,
               lane_slots=total, utilization_pct=100*used/total,
               vmult_count=counts["vmult"], vmult_active=active["vmult"],
               vmult_util_pct=(100*active["vmult"]/(width*counts["vmult"])
                               if counts["vmult"] else ""), case_sha256=case)
    mix = [dict(width=width, opcode=op, instructions=counts[op],
                instruction_share_pct=100*counts[op]/instructions, active_lanes=active[op],
                utilization_pct=100*active[op]/(width*counts[op])) for op in sorted(counts)]
    return row, mix


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        for row in rows:
            writer.writerow({k: round(v, 6) if isinstance(v, float) else v
                             for k, v in row.items()})


def run(args):
    root = args.src.resolve()
    if not (root / "main.cpp").exists() and (root / "prog2_vecintrin").is_dir():
        root /= "prog2_vecintrin"
    out = args.out / args.label
    if out.exists():
        raise ValueError(f"{out} already exists. Pick a new label to preserve the previous run.")
    revision, src = sources(root, args.ref)
    flags = shlex.split(args.cxx) + ["-std=c++17", "-O2"]
    meta = dict(label=args.label, source=revision, platform=platform.platform(),
                compiler=command(flags[:1]+["--version"], root).splitlines()[0],
                command=flags, utc=datetime.now(timezone.utc).isoformat(),
                source_sha256={k: hashlib.sha256(v.encode()).hexdigest() for k,v in src.items()},
                metric="Simulated vector instruction counts. Scalar C++ operations excluded.")
    rows, mix, checks = [], [], []
    args.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp, tempfile.TemporaryDirectory(dir=args.out) as stage:
        work, stage = Path(temp).resolve(), Path(stage)
        for w in WIDTHS:
            build(src, w, flags, work)
            # Test both sides of the vector boundary, separately from the main workload.
            for size in sorted({1, w-1, w, w+1, 2*w-1, 2*w+1} - {args.size}):
                measure(work, w, size)
                checks.append(dict(width=w, n=size, test="boundary", passed=True))
            row, ops = measure(work, w, args.size, stage/f"w{w}.log" if args.logs else None)
            checks.append(dict(width=w, n=args.size, test="benchmark", passed=True))
            rows.append(row)
            mix.extend(ops)
            print(f"W={w:2d}  {row['instructions']:>9,} instructions   "
                  f"{row['utilization_pct']:5.1f}% utilization   PASS", flush=True)
        for name, table in [("summary", rows), ("opcodes", mix), ("checks", checks)]:
            write_csv(stage / (name + ".csv"), table)
        (stage / "run.json").write_text(json.dumps(meta, indent=2)+"\n", encoding="utf-8")
        # Publish only after all four widths pass. Never modify the source directory.
        stage.rename(out)
    print(f"Saved {out.resolve()}")
    plot({args.label: rows}, out / "report.png")
    if args.baseline:
        compare(args.out, [args.baseline, args.label], out)


def compare(root, labels, dest):
    tables, changes = {}, []
    for label in labels:
        with (root / label / "summary.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        if [int(r["width"]) for r in rows] != list(WIDTHS):
            raise ValueError(f"Incomplete width sweep for {label}")
        for r in rows:
            for key in ("instructions", "n", "width"):
                r[key] = int(r[key])
            for key in ("utilization_pct", "vmult_util_pct"):
                r[key] = float(r[key]) if r[key] else float("nan")
        tables[label] = rows
    for label in labels[1:]:
        for a, b in zip(tables[labels[0]], tables[label]):
            if a["n"] != b["n"] or a["case_sha256"] != b["case_sha256"]:
                raise ValueError(f"Different inputs or reference outputs at W={a['width']}. "
                                 "Re-run both versions on the same system with matching --size.")
            ratio = a["instructions"] / b["instructions"]
            saved = 100*(1-b["instructions"]/a["instructions"])
            delta = b["utilization_pct"] - a["utilization_pct"]
            changes.append(dict(baseline=labels[0], version=label, n=a["n"], width=a["width"],
                                baseline_instructions=a["instructions"], instructions=b["instructions"],
                                instruction_ratio=ratio, reduction_pct=saved, utilization_delta_pp=delta))
            print(f"{label} vs {labels[0]}  W={a['width']:2d}   {saved:+6.1f}% saved   "
                  f"{ratio:.3f}x instruction ratio   {delta:+5.1f} pp utilization")
    dest.mkdir(parents=True, exist_ok=True)
    write_csv(dest / "comparison.csv", changes)
    plot(tables, dest / "comparison.png")


def plot(tables, path):
    """A single-version profile or a matched comparison, in a headless session."""
    plt.rcParams.update({"font.family":"DejaVu Sans", "text.color":"#18313e",
                         "axes.labelcolor":"#536875", "axes.spines.top":False,
                         "axes.spines.right":False, "axes.spines.left":False,
                         "axes.edgecolor":"#cfd8dc", "xtick.color":"#536875",
                         "ytick.color":"#536875", "font.size":11})
    names = list(tables)
    base = tables[names[0]]
    single = len(names) == 1
    fig, axes = plt.subplots(1 if single else 2, 2, figsize=(12, 5.7 if single else 9),
                             squeeze=False, facecolor="#faf9f6")
    fig.subplots_adjust(left=.079, right=.965, bottom=.19 if single else .135,
                        top=.69 if single else (.77 if len(names)<=3 else .735),
                        wspace=.24, hspace=.55)
    fig.text(.045, .936, f"CS149    /    PROGRAM 02      •      CLAMPED EXPONENT      /      N = {base[0]['n']:,}",
             color="#a6491f", size=10, weight="bold")
    fig.text(.045, .85 if single else .876,
             f"SIMD profile   /   {names[0]}" if single else "SIMD performance across versions",
             weight="bold", size=21)
    if not single:
        handles = [plt.Line2D([0],[0],color=COLORS[i], lw=4, label=name)
                   for i,name in enumerate(names)]
        fig.legend(handles=handles,loc="upper left",bbox_to_anchor=(.037,.858),
                   ncol=3,frameon=False,fontsize=10)
    x = list(range(len(WIDTHS)))

    def style(ax, title, percent=False):
        ax.set_title(title, loc="left", size=13, weight="bold", pad=15)
        ax.set_facecolor("#faf9f6")
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#dce2e1", lw=.8)
        ax.set_xticks(x)
        ax.set_xticklabels([str(w) for w in WIDTHS])
        ax.set_xlim(-.55, len(x)-.45)
        ax.set_xlabel("SIMD width (lanes)", labelpad=6)
        ax.tick_params(length=0,pad=6)
        if percent:
            ax.set_ylim(0,105)
            ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v,pos:f"{v:.0f}%"))

    a,b = axes[0]
    style(a, "Vector instructions  ·  lower is better")
    a.yaxis.set_major_formatter(plt.FuncFormatter(lambda v,pos:f"{v:,.0f}"))
    style(b, "Active lanes" if single else "Overall lane utilization", True)
    if not single:
        c,d = axes[1]
        style(c, "Instructions saved vs. first version")
        c.axhline(0,color="#354c58",lw=1)
        c.yaxis.set_major_formatter(plt.FuncFormatter(lambda v,pos:f"{v:g}%"))
        style(d, "Multiplication lane utilization", True)

    for i,(name,rows) in enumerate(tables.items()):
        color = COLORS[i]
        counts = [r["instructions"] for r in rows]
        util = [r["utilization_pct"] for r in rows]
        mul = [float(r["vmult_util_pct"] or "nan") for r in rows]
        width = .57 if single else .8/len(names)
        centers = [j + (i-(len(names)-1)/2)*width for j in x]
        a.bar(centers,counts,width*.93,color=color,zorder=2)
        b.plot(x,util,marker="o",lw=2.7,color=color,label="All instructions")
        (b if single else d).plot(x,mul,marker="D",lw=2.4,ms=6,
                                 color=COLORS[1] if single else color,label="Multiplications")
        if single:
            a.set_ylim(0,1.20*max(counts))
            for j in x:
                a.annotate(f"{counts[j]:,}",(j,counts[j]),xytext=(0,7),
                           textcoords="offset points",ha="center",weight="bold",size=10)
                for val,offset,col in [(util[j],10,color),(mul[j],-17,COLORS[1])]:
                    b.annotate(f"{val:.1f}%",(j,val),xytext=(0,offset),
                               textcoords="offset points",ha="center",size=10,color=col)
            b.legend(loc="lower center",frameon=False,ncol=2,fontsize=9)
        elif i:
            savings = [100*(1-v/r["instructions"]) for v,r in zip(counts,base)]
            step = .68/(len(names)-1)
            c.bar([j+(i-len(names)/2)*step for j in x],savings,step*.91,color=color)
            c.margins(y=.22)
            if len(names)==2:
                for j,value in enumerate(savings):
                    c.annotate(f"{value:+.1f}%" if value else "0%",(j,value),
                               xytext=(0,6 if value>=0 else -13),textcoords="offset points",
                               ha="center",size=10,color=color,weight="bold")
    if not single and all(r["instructions"]==s["instructions"]
                          for rows in tables.values() for r,s in zip(rows,base)):
        c.set_ylim(-1,1)
    fig.text(.045,.048,"Simulator counts exclude scalar C++ work. Lane utilization measures the share of active slots.",
             fontsize=10,color="#526775")
    fig.savefig(path,dpi=160,bbox_inches="tight",pad_inches=.25)
    plt.close(fig)
    print(f"Chart  {path}")


def label(s):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,23}", s):
        raise argparse.ArgumentTypeError("Use a short label, e.g. baseline or v2_mask.")
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="action", required=True)
    r = commands.add_parser("run", help="compile and verify all four widths")
    r.add_argument("label", type=label)
    r.add_argument("--baseline", type=label, help="compare against a saved run immediately")
    r.add_argument("--src", type=Path, default=Path("."), help="Program 2 directory or repo root")
    r.add_argument("--ref", help="local Git revision, e.g. b690888 (default: working files)")
    r.add_argument("--size", type=int, default=10000, help="main array length (default: 10000)")
    r.add_argument("--cxx", default=os.environ.get("CXX","g++"), help="C++17 compiler")
    r.add_argument("--logs", action="store_true", help="keep the main instruction traces")
    c = commands.add_parser("compare", help="redraw from saved results, first label is the baseline")
    c.add_argument("labels", type=label, nargs="+")
    for parser in (r,c):
        parser.add_argument("--out", type=Path, default=Path("results/simd"), help="results root")
    args=p.parse_args()
    if args.action=="compare":
        if not 2 <= len(args.labels) <= len(COLORS) or len(set(args.labels))!=len(args.labels):
            p.error("Choose 2 to 6 distinct labels, starting with your baseline.")
    elif not 1 <= args.size <= 1000000:
        p.error("--size must be in [1, 1000000]. The trace uses memory proportional to size.")
    elif args.baseline and not (args.out/args.baseline/"summary.csv").is_file():
        p.error("No saved baseline under this --out directory.")

    global plt
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        p.error("Install Matplotlib with python3 -m pip install matplotlib")
    if args.action=="run":
        run(args)
    else:
        compare(args.out,args.labels,args.out / ("compare_"+"__".join(args.labels)))


if __name__=="__main__":
    try:
        main()
    except (RuntimeError,OSError,ValueError,subprocess.TimeoutExpired) as error:
        sys.exit(f"Benchmark error: {error}")
