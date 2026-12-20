"""Quantum Volume circuit benchmark for the project's actual Optmize implementation.

Run from the backend directory with the project's Python environment
(or directly in VS Code; the backend package is located automatically):

    venv/bin/python test/test_quantum_volume_benchmark.py --extra-qiskit
    venv/bin/python test/test_quantum_volume_benchmark.py --qubits 4 6 8 --repeats 5

--extra-qiskit adds Qiskit pre-optimisation and conjugate reduction
(7 methods x 2 levels per size, as used in the report). ./run_benchmarks.sh
always passes it. Use --csv PATH to write somewhere else.

Output:
    results/benchmarks/quantum_volume/quantum_volume_benchmark.csv
    results/benchmarks/quantum_volume/quantum_volume_benchmark_interpretation.csv

All circuits have the same logical wire order, with the additional control
on the last wire. No helper qubits are allocated during output compilation.
Equivalence is verified numerically, including global phase. The written
interpretation and Qiskit comparisons are saved in a separate CSV, not
printed in the console. Inputs are fixed circuits loaded from test/qv_inputs/.
"""

import argparse
import csv
import sys
from pathlib import Path
from statistics import median
from time import perf_counter

# Locate the backend whether this script is in test/, the root, or another
# subdirectory. This also supports VS Code's Run Python File command.
PROJECT_ROOT = next(
    (p for p in Path(__file__).resolve().parents
     if (p / "quantum_api_project").is_dir()),
    None,
)
if PROJECT_ROOT is None:
    raise SystemExit(
        "Cannot locate quantum_api_project/. Put this test inside the backend."
    )
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import PermutationGate, quantum_volume
from qiskit.quantum_info import Operator
from qiskit.transpiler import PassManager
from qiskit.transpiler.passes import OptimizeAnnotated

from quantum_api_project.logic.logic_optmize import Optmize
from quantum_api_project.logic.compose_circuit import Quantum_Circuit_Composer
from quantum_api_project.model.Q_gate import Q_Data


# Same gate sets as the supplied bench_app/bench.py.
FLAT = [
    "h", "x", "y", "z", "s", "sdg", "t", "tdg",
    "rx", "ry", "rz", "p", "cx", "cz", "swap", "ccx",
]
RICH = FLAT + [
    "cp", "crx", "cry", "crz", "rxx", "ryy", "rzz", "rzx",
    "cy", "ch", "cswap",
]
QS_BASIS = [g for g in FLAT if g not in ("cz", "rx")]
OUTPUT_BASIS = ["cx", "u"]
SEED = 0


class Step1Only(Optmize):
    """Use the project's simplification rules but retain every extra control."""

    def _find_uncontrolled(self, gates, *args, **kwargs):
        return set()


class Step2Only(Optmize):
    """Use the project's structure search but bypass local simplification."""

    def _simplify(self, gates, total_qbits):
        return list(gates)


# Same random quantum-volume circuit settings as bench_app/bench.py.
# One instance per size; depth is the number of random two-qubit layers,
# not the final compiled circuit depth.
QUBIT_COUNTS = (4, 6, 8)
VOLUME_LAYERS = 2


INPUT_DIR = Path(__file__).resolve().parent / "qv_inputs"


def quantum_volume_input(n):
    """Return the project's seeded random circuit for this size.

    Qiskit does not decompose the random two-qubit blocks identically in every
    Python process, so the flattened circuit is built once, saved as QPY and
    reloaded on every later run. This keeps all runs (and
    structure_analysis.py) on exactly the same gate list. Delete the file in
    test/qv_inputs/ to build a new instance.
    """
    from qiskit import qpy

    path = INPUT_DIR / f"qv_{n}q_layers{VOLUME_LAYERS}_seed{n}.qpy"
    if path.exists():
        with path.open("rb") as f:
            return qpy.load(f)[0]
    original = quantum_volume(n, VOLUME_LAYERS, seed=n)
    rich = transpile(original, basis_gates=RICH, optimization_level=0)
    flat = transpile(rich, basis_gates=FLAT, optimization_level=0)
    INPUT_DIR.mkdir(exist_ok=True)
    with path.open("wb") as f:
        qpy.dump(flat, f)
    return flat


def to_q_data(circuit):
    """Convert Qiskit gates to the project's actual Q_Data representation."""
    return [
        Q_Data(
            gate_name=instruction.operation.name,
            qbits_index=[circuit.find_bit(q).index for q in instruction.qubits],
            params=[float(p) for p in instruction.operation.params],
        )
        for instruction in circuit.data
    ]


def add_phase_on_control(qc, phase, control):
    # A global phase of the uncontrolled circuit becomes relative phase
    # after adding the control. Q_Data cannot store circuit-wide phase.
    if abs(float(phase)) > 1e-12:
        qc.p(float(phase), control)


def gatewise_control(circuit):
    """B0: attach a Qiskit control independently to each original gate."""
    n = circuit.num_qubits
    qc = QuantumCircuit(n + 1)

    for instruction in circuit.data:
        target_wires = [
            circuit.find_bit(q).index for q in instruction.qubits
        ]
        qc.append(
            instruction.operation.control(1),
            [n] + target_wires,
        )

    add_phase_on_control(qc, circuit.global_phase, n)
    return qc


def project_control(circuit, optimiser_class=Optmize):
    """Call the actual project algorithm and the actual circuit composer."""
    n = circuit.num_qubits
    optimiser = optimiser_class()
    gates = to_q_data(circuit)

    output = optimiser.optmize_quantum_gate(n, gates)
    qc = Quantum_Circuit_Composer().build_circuit(n + 1, output)
    add_phase_on_control(qc, circuit.global_phase, n)

    return qc


def qiskit_control(circuit):
    """Qiskit control() on the entire flattened quantum-volume circuit."""
    n = circuit.num_qubits
    qc = QuantumCircuit(n + 1)
    qc.compose(circuit.control(1), [n] + list(range(n)), inplace=True)
    return qc


def qiskit_optimiser(circuit):
    """Qiskit level-3 simplification first, then control every gate."""
    n = circuit.num_qubits
    simpler = transpile(
        circuit,
        basis_gates=QS_BASIS,
        optimization_level=3,
        seed_transpiler=SEED,
        qubits_initially_zero=False,
    )

    # Write back the final wire permutation that Qiskit may elide.
    # This is required for a controlled circuit to preserve its logical wires.
    if simpler.layout is not None:
        permutation = simpler.layout.final_index_layout()
        if permutation != list(range(n)):
            simpler.append(PermutationGate(permutation), list(range(n)))

    flat = transpile(
        simpler,
        basis_gates=FLAT,
        optimization_level=0,
        seed_transpiler=SEED,
        qubits_initially_zero=False,
    )
    return gatewise_control(flat)


def qiskit_reduction(circuit):
    """Qiskit's annotated-operation conjugate reduction (B3)."""
    n = circuit.num_qubits
    qc = QuantumCircuit(n + 1)
    qc.append(
        circuit.to_gate().control(1, annotated=True),
        [n] + list(range(n)),
    )
    return PassManager([OptimizeAnnotated(basis_gates=FLAT)]).run(qc)


def lower(circuit, level):
    """Equal compilation settings for every method."""
    return transpile(
        circuit,
        basis_gates=OUTPUT_BASIS,
        optimization_level=level,
        seed_transpiler=SEED,
        qubits_initially_zero=False,
    )


def matrix(circuit):
    # Operator.from_circuit accounts for a final transpiler wire permutation.
    return Operator.from_circuit(circuit).data


def equivalent(circuit, reference):
    # Do NOT use Operator.equiv(): it ignores global phase.
    return bool(np.allclose(matrix(circuit), reference, atol=1e-8, rtol=0))


def timed_build(builder, repeats):
    """Median controlled-circuit construction time, after one warm-up.

    Includes gate conversion and circuit assembly for the proposed method.
    Excludes the later basis translation and equivalence verification.
    """
    builder()  # warm-up
    times = []
    for _ in range(repeats):
        start = perf_counter()
        result = builder()
        times.append(perf_counter() - start)
    return result, 1000.0 * median(times)


def benchmark(qubits, repeats, extra_qiskit):
    flat = quantum_volume_input(qubits)
    n = flat.num_qubits
    reference = matrix(qiskit_control(flat))

    methods = {
        "B0": lambda: gatewise_control(flat),
        "Step1": lambda: project_control(flat, Step1Only),
        "Step2": lambda: project_control(flat, Step2Only),
        "Ours": lambda: project_control(flat, Optmize),
        "Qiskit_control": lambda: qiskit_control(flat),
    }
    if extra_qiskit:
        methods["Qiskit_optimiser"] = lambda: qiskit_optimiser(flat)
        methods["Qiskit_reduction"] = lambda: qiskit_reduction(flat)

    rows = []
    baselines = {}
    print(f"\nQuantum Volume: {n} input qubits, {n + 1} controlled qubits, "
          f"layers={VOLUME_LAYERS}, seed={n}")
    print(f"{'Method':<19} {'Lvl':>3} {'CX':>6} {'Depth':>7} "
          f"{'Saved %':>9} {'Build ms':>10} {'Equivalent':>11}")

    for method, builder in methods.items():
        circuit, elapsed = timed_build(builder, repeats)
        built_ok = equivalent(circuit, reference)

        for level in (0, 3):
            compiled = lower(circuit, level)
            equivalent_ok = built_ok and equivalent(compiled, reference)
            cx_count = int(compiled.count_ops().get("cx", 0))
            depth = compiled.depth()

            if method == "B0":
                baselines[level] = cx_count

            baseline = baselines[level]
            reduction = 100.0 * (baseline - cx_count) / baseline if baseline else 0.0

            row = {
                "volume_layers": VOLUME_LAYERS,
                "circuit_seed": n,
                "input_qubits": n,
                "controlled_qubits": n + 1,
                "input_gates": len(flat.data),
                "method": method,
                "optimisation_level": level,
                "cnot_count": cx_count,
                "depth": depth,
                "cnot_reduction_percent_vs_b0": round(reduction, 3),
                "median_build_ms": round(elapsed, 6),
                "equivalent": equivalent_ok,
            }
            rows.append(row)
            print(f"{method:<19} {level:>3} {cx_count:>6} {depth:>7} "
                  f"{reduction:>8.1f}% {elapsed:>10.3f} {str(equivalent_ok):>11}")

    # The reductions are additive when both are normalised by B0.
    by_method = {
        r["method"]: r["cnot_count"]
        for r in rows if r["optimisation_level"] == 0
    }
    b0, step1, ours = (by_method[m] for m in ("B0", "Step1", "Ours"))
    if b0:
        print(f"Level 0: saved before control = {(b0-step1)/b0*100:.2f}%, "
              f"after control = {(step1-ours)/b0*100:.2f}%, "
              f"total = {(b0-ours)/b0*100:.2f}%")

    return rows


def comparison_rows(rows):
    """Produce simple written interpretations for the CSV, not the console."""
    grouped = {}
    for row in rows:
        key = (row["input_qubits"], row["optimisation_level"])
        grouped.setdefault(key, {})[row["method"]] = row

    def change(a, b):
        return 100 * (a - b) / b if b else None

    def difference(a, b):
        d = change(a, b)
        if a == b:
            return "unchanged"
        if d is None:
            return "higher (zero baseline)"
        return f"{abs(d):.1f}% {'lower' if d < 0 else 'higher'}"

    results = []
    for (n, level), methods in sorted(grouped.items()):
        ours = methods.get("Ours")
        if ours is None:
            continue
        for name, qiskit in sorted(methods.items()):
            if not name.startswith("Qiskit_"):
                continue
            valid = bool(ours["equivalent"] and qiskit["equivalent"])
            result = {
                "section": "Comparison",
                "input_qubits": n,
                "optimisation_level": level,
                "compared_with": name,
                "cnot_percent_change_vs_qiskit": "",
                "depth_percent_change_vs_qiskit": "",
                "build_time_ratio_ours_over_qiskit": "",
                "equivalent": valid,
            }
            if not valid:
                result["interpretation"] = (
                    "At least one equivalence check failed. This comparison "
                    "is excluded from performance conclusions."
                )
            else:
                oc, qc = ours["cnot_count"], qiskit["cnot_count"]
                od, qd = ours["depth"], qiskit["depth"]
                ot, qt = ours["median_build_ms"], qiskit["median_build_ms"]
                dc, dd = change(oc, qc), change(od, qd)
                ratio = ot / qt if qt > 0 else None
                result["cnot_percent_change_vs_qiskit"] = round(dc, 3) if dc is not None else ""
                result["depth_percent_change_vs_qiskit"] = round(dd, 3) if dd is not None else ""
                result["build_time_ratio_ours_over_qiskit"] = round(ratio, 3) if ratio is not None else ""
                if ratio is None or ratio <= 0:
                    time_text = "the construction-time ratio is unavailable"
                elif ratio > 1:
                    time_text = f"construction takes {ratio:.2f} times as long"
                elif ratio < 1:
                    time_text = f"construction takes {ratio:.2f} times the Qiskit time"
                else:
                    time_text = "construction time is unchanged"
                result["interpretation"] = (
                    f"Compared with {name}, the proposed method has a "
                    f"{difference(oc, qc)} CNOT count and "
                    f"{difference(od, qd)} circuit depth; {time_text}. "
                    "Both outputs passed circuit equivalence."
                ).replace("a unchanged", "an unchanged")
            results.append(result)
    return results


def interpret_results(rows):
    """Produce a short report-ready interpretation of the measured results."""
    failed = sum(not r["equivalent"] for r in rows)
    if failed:
        return (
            f"{len(rows) - failed} of {len(rows)} equivalence checks passed. "
            "The failed checks indicate that some resulting circuits "
            "do not match the reference within the numerical tolerance. "
            "The failed cases must be investigated before drawing an overall "
            "conclusion about optimisation effectiveness."
        )

    by_key = {
        (r["input_qubits"], r["optimisation_level"], r["method"]): r
        for r in rows
    }
    sizes = sorted({r["input_qubits"] for r in rows})

    def get(n, level, method, metric="cnot_count"):
        return by_key[n, level, method][metric]

    def compare(pairs):
        return (
            sum(a < b for a, b in pairs),
            sum(a == b for a, b in pairs),
            sum(a > b for a, b in pairs),
        )

    def describe(pairs):
        lower, equal, higher = compare(pairs)
        return (f"lower for {lower} of {len(pairs)} tested sizes, "
                f"unchanged for {equal}, and higher for {higher}")

    level0 = [(get(n, 0, "Ours"), get(n, 0, "B0")) for n in sizes]
    level3 = [(get(n, 3, "Ours"), get(n, 3, "B0")) for n in sizes]
    before = [(get(n, 0, "Step1"), get(n, 0, "B0")) for n in sizes]
    after = [(get(n, 0, "Ours"), get(n, 0, "Step1")) for n in sizes]
    depth = [(get(n, 3, "Ours", "depth"), get(n, 3, "B0", "depth")) for n in sizes]
    methods = sorted({r["method"] for r in rows if r["method"].startswith("Qiskit_")})
    qiskit_pairs = [
        (get(n, 3, "Ours"), min(get(n, 3, m) for m in methods))
        for n in sizes
    ]
    savings = [
        (n, 100 * (baseline - ours) / baseline)
        for n, (ours, baseline) in zip(sizes, level0) if baseline > 0
    ]
    times = [get(n, 0, "Ours", "median_build_ms") for n in sizes]

    paragraphs = [
        f"All {len(rows)} equivalence checks passed for the {len(sizes)} "
        "quantum-volume circuit sizes, indicating that the tested outputs "
        "preserved the intended controlled operation within the numerical tolerance. "
        f"Compared with gate-by-gate control (B0), the CNOT count was "
        f"{describe(level0)} at optimisation level 0 and "
        f"{describe(level3)} at level 3."
    ]
    if savings:
        best = max(savings, key=lambda x: x[1])
        worst = min(savings, key=lambda x: x[1])
        paragraphs[0] += (
            f" At level 0, the best relative CNOT saving was {best[1]:.1f}% "
            f"({best[0]} input qubits), while the smallest saving was "
            f"{worst[1]:.1f}% ({worst[0]} input qubits). "
            "A negative saving represents an increase in cost."
        )
    paragraphs.append(
        f"At level 0, local simplification (Step 1) made the CNOT count "
        f"{describe(before)} compared with B0. Adding structural "
        f"optimisation made it {describe(after)} compared with Step 1 alone. "
        f"At level 3, circuit depth was {describe(depth)} compared with B0. "
        f"The CNOT count was {describe(qiskit_pairs)} compared with the "
        f"tested Qiskit baseline with the lowest CNOT count at each size."
    )
    paragraphs.append(
        f"The median controlled-circuit construction time of the proposed "
        f"method ranged from {min(times):.3f} to {max(times):.3f} ms. "
        "This excludes output compilation and equivalence testing. "
        "These observations apply to the tested circuits and compilation "
        "settings; they do not establish performance on quantum hardware "
        "or all randomly generated circuits. Only one seeded circuit per size "
        "was tested. This benchmark measures optimisation of quantum-volume-style "
        "circuits, not the hardware Quantum Volume score."
    )
    return "\n\n".join(paragraphs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qubits", type=int, nargs="+", default=list(QUBIT_COUNTS),
                        help="Qubit counts: 4, 6 and/or 8 (fixed inputs in test/qv_inputs/).")
    parser.add_argument("--repeats", type=int, default=5,
                        help="Timed builds per method; the median is reported (default 5).")
    parser.add_argument("--extra-qiskit", action="store_true",
                        help="Also run Qiskit_optimiser and Qiskit_reduction (7 methods x 2 levels = 14 checks per size, as in the report).")
    parser.add_argument("--csv", type=Path, default=PROJECT_ROOT / "results" / "benchmarks" / "quantum_volume" / "quantum_volume_benchmark.csv",
                        help="Output CSV (default results/benchmarks/quantum_volume/quantum_volume_benchmark.csv). Interpretation file is written next to it.")
    args = parser.parse_args()

    if any(n not in QUBIT_COUNTS for n in args.qubits):
        parser.error("--qubits must be 4, 6 or 8 (same sizes as the original benchmark).")
    if args.repeats < 1:
        parser.error("--repeats must be at least one.")

    rows = []
    for n in args.qubits:
        rows.extend(benchmark(n, args.repeats, args.extra_qiskit))

    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    failures = [r for r in rows if not r["equivalent"]]
    print(f"\nResults saved to {args.csv}")
    print(f"Equivalence: {len(rows) - len(failures)}/{len(rows)} passed.")
    interpretation_rows = comparison_rows(rows)
    interpretation_rows.append({
        "section": "Overall interpretation",
        "interpretation": interpret_results(rows),
    })
    interpretation_path = args.csv.with_name(args.csv.stem + "_interpretation.csv")
    interpretation_fields = [
        "section", "input_qubits", "optimisation_level", "compared_with",
        "cnot_percent_change_vs_qiskit", "depth_percent_change_vs_qiskit",
        "build_time_ratio_ours_over_qiskit", "equivalent", "interpretation",
    ]
    with interpretation_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=interpretation_fields)
        writer.writeheader()
        writer.writerows(interpretation_rows)
    print(f"Interpretation saved to {interpretation_path}")
    if failures:
        # Keep the results for debugging, but do not claim a valid benchmark.
        raise SystemExit(1)


if __name__ == "__main__":
    main()
