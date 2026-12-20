"""Explain the benchmark results: what the optimiser does to each test circuit.

Run:  python3 analysis/structure_analysis.py

For every test circuit and size this script builds the same flattened input
circuit as the benchmark script, runs the project's Optmize steps one by one
and records:
  * how many gates the simplification (Step 1) removes,
  * how many gates the structure search (Step 2) leaves uncontrolled,
  * which gate types stay controlled.

It also writes the CNOT cost of every gate in the input gate set, on its own
and with one control added, so the report can explain why some circuits gain
more than others.

Outputs (in results/analysis/):
  structure.csv  one row per circuit and size
  gate_cost.csv  one row per gate type

Note: the quantum volume input is not reproducible between runs (Qiskit's
synthesis of the random two-qubit blocks varies), so its row describes a
circuit of the same kind, not the exact circuit of the benchmark run.
"""

import csv
import importlib.util
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEST = ROOT / "test"
OUT = ROOT / "results" / "analysis"
sys.path.insert(0, str(ROOT))

from qiskit import QuantumCircuit, transpile  # noqa: E402
from qiskit.circuit.library import (  # noqa: E402
    CCXGate, CXGate, CZGate, HGate, PhaseGate, RXGate, RYGate, RZGate,
    SdgGate, SGate, SwapGate, TdgGate, TGate, XGate, YGate, ZGate,
)

from quantum_api_project.logic.logic_optmize import Optmize  # noqa: E402

# key, script, input builder, sizes passed to the builder
CIRCUITS = [
    ("cdkm", "test_cdkm_benchmark.py", "cdkm_input", [1, 2, 3]),
    ("vbe", "test_vbe_adder_benchmark .py", "vbe_input", [1, 2, 3]),
    ("qftadd", "test_qft_adder_benchmark.py", "qft_adder_input", [2, 3, 4]),
    ("qft", "test_qft_benchmark.py", "qft_input", [4, 6, 8]),
    ("mcx", "test_mcx_benchmark.py", "mcx_input", [3, 4, 5]),
    ("grover", "test_grover_iterate_benchmark.py", "grover_input", [3, 4, 5, 6, 7]),
    ("heis", "test_heisenberg_benchmark.py", "heisenberg_input", [4, 6, 8]),
    ("qv", "test_quantum_volume_benchmark.py", "quantum_volume_input", [4, 6, 8]),
]

GATES = [
    ("h", HGate(), 1), ("x", XGate(), 1), ("y", YGate(), 1), ("z", ZGate(), 1),
    ("s", SGate(), 1), ("sdg", SdgGate(), 1), ("t", TGate(), 1),
    ("tdg", TdgGate(), 1), ("rx", RXGate(0.3), 1), ("ry", RYGate(0.3), 1),
    ("rz", RZGate(0.3), 1), ("p", PhaseGate(0.3), 1), ("cx", CXGate(), 2),
    ("cz", CZGate(), 2), ("swap", SwapGate(), 2), ("ccx", CCXGate(), 3),
]


def load_module(script):
    spec = importlib.util.spec_from_file_location(
        "bench_" + script.replace(" ", "_").removesuffix(".py"), TEST / script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cnots(circuit):
    out = transpile(circuit, basis_gates=["cx", "u"], optimization_level=0,
                    seed_transpiler=0)
    return out.count_ops().get("cx", 0)


def gate_costs():
    rows = []
    for name, gate, k in GATES:
        plain = QuantumCircuit(k)
        plain.append(gate, range(k))
        ctrl = QuantumCircuit(k + 1)
        ctrl.append(gate.control(1), range(k + 1))
        rows.append({"gate": name, "cnot_plain": cnots(plain),
                     "cnot_controlled": cnots(ctrl)})
    return rows


def analyse(key, module, builder, size):
    if key == "cdkm":
        # Same input as test_cdkm_benchmark.py --min-gates 0: one adder, not repeated.
        circuit = getattr(module, builder)(size, 0)
    else:
        circuit = getattr(module, builder)(size)
    n = circuit.num_qubits
    gates = module.to_q_data(circuit)
    opt = Optmize()
    for g in gates:
        opt._validate(g, n)
    simplified = opt._simplify(list(gates), n)
    skip = opt._find_uncontrolled(simplified)
    controlled = Counter(g.gate_name for i, g in enumerate(simplified)
                         if i not in skip)
    uncontrolled = Counter(g.gate_name for i, g in enumerate(simplified)
                           if i in skip)
    return {
        "key": key,
        "input_qubits": n,
        "input_gates": len(gates),
        "after_simplify": len(simplified),
        "uncontrolled": len(skip),
        "controlled": len(simplified) - len(skip),
        "uncontrolled_percent": round(100 * len(skip) / len(simplified), 2)
        if simplified else 0.0,
        "controlled_types": ";".join(f"{k}:{v}" for k, v in controlled.most_common()),
        "uncontrolled_types": ";".join(f"{k}:{v}" for k, v in uncontrolled.most_common()),
    }


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {path}")


def main():
    rows = []
    for key, script, builder, sizes in CIRCUITS:
        module = load_module(script)
        for size in sizes:
            rows.append(analyse(key, module, builder, size))
    write(OUT / "structure.csv", rows)
    write(OUT / "gate_cost.csv", gate_costs())


if __name__ == "__main__":
    main()
