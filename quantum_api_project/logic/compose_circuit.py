import io
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import matplotlib.pyplot as plt
from django.http import HttpResponse
from qiskit import QuantumCircuit
from qiskit.circuit.library import (
    MCXGate,
    TGate,
    TdgGate,
    SGate,
    SdgGate,
    get_standard_gate_name_mapping,
)

from quantum_api_project.model.Q_gate import Q_Data


@dataclass
class CircuitPart:
    """One sub-circuit and where its qubits land on the combined circuit."""
    total_qbits: int
    gates: List[Q_Data]
    qubit_map: Optional[List[int]] = None   # qubit_map[i] = wire of the big circuit for part qubit i


class Quantum_Circuit_Composer:
    """Builds circuits from Q_Data lists and joins them with QuantumCircuit.compose."""

    # ------------------------------------------------------------------ build
    def build_circuit(self, total_qbits: int, datas: List[Q_Data]) -> QuantumCircuit:
        """Turn a list of Q_Data into a QuantumCircuit (no measurement, no drawing)."""
        qc = QuantumCircuit(total_qbits)

        for data in datas:
            idx = data.qbits_index
            angle = data.params[0] if data.params else np.pi / 2

            match data.gate_name.lower():
                # single-qubit gates
                case 'h':    qc.h(idx[0])
                case 'x':    qc.x(idx[0])
                case 'y':    qc.y(idx[0])
                case 'z':    qc.z(idx[0])
                case 's':    qc.s(idx[0])
                case 'sdg':  qc.sdg(idx[0])
                case 't':    qc.t(idx[0])
                case 'tdg':  qc.tdg(idx[0])
                case 'rx':   qc.rx(angle, idx[0])
                case 'ry':   qc.ry(angle, idx[0])
                case 'rz':   qc.rz(angle, idx[0])
                case 'p':    qc.p(angle, idx[0])

                # controlled gates: controls first, target last
                case 'cx':   qc.cx(idx[0], idx[1])
                case 'cy':   qc.cy(idx[0], idx[1])
                case 'cz':   qc.cz(idx[0], idx[1])
                case 'ch':   qc.ch(idx[0], idx[1])
                case 'crx':  qc.crx(angle, idx[0], idx[1])
                case 'cry':  qc.cry(angle, idx[0], idx[1])
                case 'crz':  qc.crz(angle, idx[0], idx[1])
                case 'cp':   qc.cp(angle, idx[0], idx[1])
                case 'swap': qc.swap(idx[0], idx[1])
                case 'cswap': qc.cswap(*idx)
                case 'ccx':  qc.ccx(idx[0], idx[1], idx[2])
                case 'mcx':
                    controls, target = idx[:-1], idx[-1]
                    qc.append(MCXGate(len(controls)), controls + [target])
                case 'ct':   qc.append(TGate().control(1), idx[:2])
                case 'ctdg': qc.append(TdgGate().control(1), idx[:2])
                case 'cs':   qc.append(SGate().control(1), idx[:2])
                case 'csdg': qc.append(SdgGate().control(1), idx[:2])

                case _:
                    self._append_generic_controlled(qc, data)

        return qc

    def _append_generic_controlled(self, qc: QuantumCircuit, data: Q_Data) -> None:
        """Fallback: 'c' + known gate name -> Qiskit's .control(1) version of that gate."""
        name = data.gate_name.lower()
        mapping = get_standard_gate_name_mapping()

        if name.startswith('c') and name[1:] in mapping:
            base = mapping[name[1:]]
            if base.params:
                params = data.params if data.params else [np.pi / 2] * len(base.params)
                base = type(base)(*params)
            qc.append(base.control(1), data.qbits_index)
            return

        raise ValueError(
            f"Unknown gate structure or unsupported gate configuration: "
            f"gate_name='{data.gate_name}', qbits_index={data.qbits_index}"
        )

    # ---------------------------------------------------------------- compose
    def compose_circuits(self, parts: List[CircuitPart], total_qbits: int) -> QuantumCircuit:
        """
        Join several parts into one circuit, in order.
        Parts that map a qubit to the same wire are connected on that wire.
        """
        combined = QuantumCircuit(total_qbits)

        for n, part in enumerate(parts):
            qmap = part.qubit_map if part.qubit_map is not None else list(range(part.total_qbits))
            self._validate_map(n, part, qmap, total_qbits)

            sub = self.build_circuit(part.total_qbits, part.gates)
            combined.compose(sub, qubits=qmap, inplace=True)

        return combined

    @staticmethod
    def _validate_map(n: int, part: CircuitPart, qmap: List[int], total_qbits: int) -> None:
        if len(qmap) != part.total_qbits:
            raise ValueError(
                f"Part {n}: qubit_map has {len(qmap)} entries but the part has {part.total_qbits} qubits"
            )
        if len(set(qmap)) != len(qmap):
            raise ValueError(f"Part {n}: qubit_map contains duplicate wires {qmap}")
        for w in qmap:
            if not 0 <= w < total_qbits:
                raise ValueError(f"Part {n}: wire {w} out of range (0..{total_qbits - 1})")

    # ------------------------------------------------------------------- draw
    def to_png_bytes(self, qc: QuantumCircuit, measure: bool = True) -> bytes:
        """Draw the final circuit. measure_all() is called once, here, on a copy."""
        qc = qc.copy()
        if measure:
            qc.measure_all()

        fig = qc.draw(output='mpl', fold=-1)
        buf = io.BytesIO()
        fig.savefig(buf, format='png', bbox_inches='tight')
        plt.close(fig)
        buf.seek(0)
        return buf.getvalue()

    def draw(self, qc: QuantumCircuit, measure: bool = True) -> HttpResponse:
        return HttpResponse(self.to_png_bytes(qc, measure), content_type='image/png')

    def draw_composed(self, parts: List[CircuitPart], total_qbits: int) -> HttpResponse:
        return self.draw(self.compose_circuits(parts, total_qbits))