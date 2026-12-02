"""
Quantum Optimization Truth Table
Save this file as 'optimizer_rules.py' to use as a lookup engine for your compiler.
"""

# ---------------------------------------------------------------------
# 1. THE INVERSE MAP
# For fixed gates, defines the exact mathematical inverse partner name.
# If a gate is its own inverse (self-inverse), it points to itself.
# ---------------------------------------------------------------------
INVERSE_MAP = {
    # Self-Inverse Gates (G * G = I)
    "h": "h",
    "x": "x",
    "y": "y",
    "z": "z",
    "cx": "cx",
    "ccx": "ccx",
    
    # Matching Partner Pairs (G * G_dag = I)
    "t": "tdg",
    "tdg": "t",
    "s": "sdg",
    "sdg": "s"
    
}

# ---------------------------------------------------------------------
# 2. CONTINUOUS ROTATION GATES
# Lists gates whose angles add together when they are placed back-to-back.
# If the sum of their angles equals 0, they cancel out entirely.
# ---------------------------------------------------------------------
ROTATION_GATES = {"rx", "ry", "rz", "p"}


# ---------------------------------------------------------------------
# 3. THE COMMUTATION (GHOST SLIDING) RULES
# Defines what single-qubit gates can slide past multi-qubit gates.
# Format:
#   "gate_name": {"target_gate_name": ["list", "of", "allowed", "roles"]}
#
# Roles key:
#   "control" = Can slide past the dot (●) part of the multi-qubit gate.
#   "target"  = Can slide past the cross (⊕) part of the multi-qubit gate.
# ---------------------------------------------------------------------
COMMUTATION_RULES = {
    # Phase gates can slide through CNOT/Toffoli CONTROL pins, but NOT targets
    "z":   {"cx": ["control"], "ccx": ["control"]},
    "rz":  {"cx": ["control"], "ccx": ["control"]},
    "p":   {"cx": ["control"], "ccx": ["control"]},
    "t":   {"cx": ["control"], "ccx": ["control"]},
    "tdg": {"cx": ["control"], "ccx": ["control"]},
    "s":   {"cx": ["control"], "ccx": ["control"]},
    "sdg": {"cx": ["control"], "ccx": ["control"]},
    
    # Bit-flip gates can slide through CNOT/Toffoli TARGET pins, but NOT controls
    "x":   {"cx": ["target"]},
    "rx":  {"cx": ["target"]}
}

# ---------------------------------------------------------------------
# 4. HARD BLOCKERS
# These operations completely freeze the timeline on their qubits.
# Absolutely nothing can slide past them under any circumstance.
# ---------------------------------------------------------------------
HARD_BLOCKERS = {"measure", "reset", "barrier"}




from typing import List, Optional

from quantum_api_project.model.Q_gate import Q_Data

# Gates that are their own inverse: two identical ones in a row cancel.
# Change the names to match what your Q_Data uses.
SELF_INVERSE = {"X", "Y", "Z", "H", "CX", "CZ", "SWAP", "CCX"}


class Optmize:
    def __init__(self):
        self.optmized: List[Q_Data] = []

    def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
        result: List[Optional[Q_Data]] = []                 # kept gates (None = cancelled)
        on_qubit = [[] for _ in range(total_qbits)]         # one list per qubit: positions in result

        for gate in gates:
            # 1. CHECK: the lists of every qubit this gate touches
            stacks = [on_qubit[q] for q in gate.qubits]

            # last gate on each of those qubits (None if the qubit has no gate yet)
            tops = {s[-1] if s else None for s in stacks}

            # all qubits agree on the same previous gate -> that's the candidate
            prev = next(iter(tops)) if len(tops) == 1 else None

            # 2. DECIDE + 3. UPDATE
            if (
                prev is not None
                and gate.name in SELF_INVERSE
                and result[prev].name == gate.name
                and result[prev].qubits == gate.qubits
            ):
                result[prev] = None          # cancel the earlier gate (the new one is never added)
                for s in stacks:
                    s.pop()                  # remove it from every qubit list
            else:
                result.append(gate)
                for s in stacks:
                    s.append(len(result) - 1)  # record its position on every qubit list

        self.optmized = [g for g in result if g is not None]
        return self.optmized