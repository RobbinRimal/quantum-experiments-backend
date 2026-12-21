"""Check /api/compose payload: optimised composed circuit == each part's control(1), same wires."""
import json, os, sys
sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quantum_api_project.settings")
import django; django.setup()
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from quantum_api_project.model.Q_gate import Q_Data
from quantum_api_project.logic.logic_optmize import Optmize
from quantum_api_project.logic.compose_circuit import Quantum_Circuit_Composer, CircuitPart

path = sys.argv[1] if len(sys.argv) > 1 else "payloads/compose/01_two_parts.json"
body = json.load(open(path)); W = body["total_qbits"]
comp = Quantum_Circuit_Composer()
ref = QuantumCircuit(W); parts = []
for n, raw in enumerate(body["parts"]):
    N = raw["total_qbits"]
    gates = [Q_Data(gate_name=g["gate_name"], qbits_index=list(g["qbits_index"]), params=list(g.get("params", []))) for g in raw["gates"]]
    qin = comp.build_circuit(N, gates)
    ctrl = QuantumCircuit(N + 1); ctrl.append(qin.to_gate().control(1), [N] + list(range(N)))
    ref.compose(ctrl, qubits=raw["qubit_map"], inplace=True)
    out = Optmize().optmize_quantum_gate(N, gates)
    c = sum(1 for g in out if N in g.qbits_index)
    part_ok = Operator(ctrl) == Operator(comp.build_circuit(N + 1, out))
    print(f"part {n}: qubits={N} gates_in={len(gates)} gates_out={len(out)} controlled={c} exact={part_ok}")
    print("   ", " ".join(f"{g.gate_name}{g.qbits_index}" for g in out))
    parts.append(CircuitPart(total_qbits=N + 1, gates=out, qubit_map=raw["qubit_map"]))
got = comp.compose_circuits(parts, W)
print(f"composed: width={W} gates={got.size()} exact={Operator(ref) == Operator(got)}")
