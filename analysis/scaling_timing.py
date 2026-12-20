"""Timing-only scaling run beyond the sizes of the main benchmark.

Run:  python3 analysis/scaling_timing.py

The main benchmark stops at about ten qubits because its equivalence check
builds the full unitary matrix. This script builds larger instances of three
test circuits, times the project's optimiser (Simplify+Skip) and gate-by-gate
control (Control-all) exactly as the benchmark scripts do (median of 5 builds
after one warm-up), and counts CNOTs after translation to {cx, u} at
optimisation level 0. It does NOT check equivalence: the larger circuits are
too big for a full matrix comparison.

Output: results/analysis/scaling.csv.
"""

import csv
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEST = ROOT / "test"
OUT = ROOT / "results" / "analysis"
sys.path.insert(0, str(ROOT))

# key, script, input builder, sizes passed to the builder
CASES = [
    ("cdkm", "test_cdkm_benchmark.py", "cdkm_input", [4, 8, 16, 32]),
    ("qft", "test_qft_benchmark.py", "qft_input", [8, 16, 24, 32]),
    ("heis", "test_heisenberg_benchmark.py", "heisenberg_input", [8, 16, 32, 64]),
]
REPEATS = 5


def load_module(script):
    spec = importlib.util.spec_from_file_location(
        "bench_" + script.removesuffix(".py"), TEST / script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    rows = []
    for key, script, builder, sizes in CASES:
        m = load_module(script)
        for size in sizes:
            flat = getattr(m, builder)(size)
            n = flat.num_qubits
            b0, b0_ms = m.timed_build(lambda: m.gatewise_control(flat), REPEATS)
            ours, ours_ms = m.timed_build(lambda: m.project_control(flat, m.Optmize),
                                          REPEATS)
            b0_cx = int(m.lower(b0, 0).count_ops().get("cx", 0))
            ours_cx = int(m.lower(ours, 0).count_ops().get("cx", 0))
            row = {
                "key": key,
                "input_qubits": n,
                "input_gates": len(flat.data),
                "control_all_cnot": b0_cx,
                "ours_cnot": ours_cx,
                "saving_percent": round(100 * (b0_cx - ours_cx) / b0_cx, 2),
                "control_all_ms": round(b0_ms, 3),
                "ours_ms": round(ours_ms, 3),
            }
            rows.append(row)
            print(row, flush=True)
    path = OUT / "scaling.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
