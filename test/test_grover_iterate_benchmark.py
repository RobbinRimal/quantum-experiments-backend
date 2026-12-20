"""Grover iterate benchmark for the project's actual Optmize implementation.

Run from the backend directory with the project's Python environment
(or directly in VS Code; the backend package is located automatically):

    venv/bin/python test/test_grover_iterate_benchmark.py --extra-qiskit
    venv/bin/python test/test_grover_iterate_benchmark.py --qubits 3 4 5 6 7 --repeats 5

--extra-qiskit adds Qiskit pre-optimisation and conjugate reduction
(7 methods x 2 levels per size, as used in the report). ./run_benchmarks.sh
always passes it. Use --csv PATH to write somewhere else.

Output:
    results/benchmarks/grover_iterate/grover_iterate_benchmark.csv

All circuits have the same logical wire order, with the additional control
on the last wire. No helper qubits are allocated during output compilation.
Equivalence is verified numerically, including global phase.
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
from qiskit.circuit.library import PermutationGate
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


# The same marked states and wire ordering as bench_app/bench.py.
MARKED_STATES = {3: "101", 4: "1010", 5: "10110",
                 6: "101101", 7: "1011010"}


def grover_step(n, marked):
    """One Grover iterate: phase oracle followed by the diffuser.

    Uses the exact circuit and global-phase convention from bench_app/bench.py.
    The marked string lists qubits from q0 to q(n-1), not display order.
    """
    qc = QuantumCircuit(n)

    def mcz():
        qc.h(n - 1)
        qc.mcx(list(range(n - 1)), n - 1)
        qc.h(n - 1)

    zeros = [q for q in range(n) if marked[q] == "0"]
    for q in zeros:
        qc.x(q)
    mcz()
    for q in zeros:
        qc.x(q)
    qc.h(range(n))
    qc.x(range(n))
    mcz()
    qc.x(range(n))
    qc.h(range(n))
    return qc


def grover_input(n):
    original = grover_step(n, MARKED_STATES[n])
    rich = transpile(original, basis_gates=RICH, optimization_level=0)
    return transpile(rich, basis_gates=FLAT, optimization_level=0)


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
    """Qiskit control() on the entire flattened Grover iterate circuit."""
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
    flat = grover_input(qubits)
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
    print(f"\nGrover iterate: {n} input qubits, {n + 1} controlled qubits, "
          f"marked= {MARKED_STATES[n]} (q0 first)")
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
                "marked_state_q0_first": MARKED_STATES[n],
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qubits", type=int, nargs="+", default=[3, 4, 5, 6, 7],
                        help="Search-register qubit counts, 3-7 (full-matrix checks).")
    parser.add_argument("--repeats", type=int, default=5,
                        help="Timed builds per method; the median is reported (default 5).")
    parser.add_argument("--extra-qiskit", action="store_true",
                        help="Also run Qiskit_optimiser and Qiskit_reduction (7 methods x 2 levels = 14 checks per size, as in the report).")
    parser.add_argument("--csv", type=Path, default=PROJECT_ROOT / "results" / "benchmarks" / "grover_iterate" / "grover_iterate_benchmark.csv",
                        help="Output CSV (default results/benchmarks/grover_iterate/grover_iterate_benchmark.csv).")
    args = parser.parse_args()

    if any(n not in MARKED_STATES for n in args.qubits):
        parser.error("--qubits must be between 3 and 7 (full-matrix checks).")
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
    if failures:
        # Keep the results for debugging, but do not claim a valid benchmark.
        raise SystemExit(1)


if __name__ == "__main__":
    main()
