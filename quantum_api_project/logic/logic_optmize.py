import logging
import math
from dataclasses import replace
from typing import Callable, List, Optional, Union

from qiskit.circuit.library import get_standard_gate_name_mapping
from quantum_api_project.model.Q_gate import Q_Data

logger = logging.getLogger(__name__)

class UnknownGateError(ValueError, KeyError):
    """Gate has no known controlled version. Still a KeyError (what the old code raised)
    so existing `except KeyError` handlers keep working."""
    def __str__(self):
        return Exception.__str__(self)


CANCEL = object()   # sentinel: "remove both gates"
Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

SELF_INVERSE = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "mcx", "swap"}
SYMMETRIC = {"cz", "swap"}          # same gate whichever way round the two qubits are listed
_MACRO = "__macro__"                # placeholder for an already-resolved block (see _find_uncontrolled)
PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# which turns into a real phase once the gate is controlled)
ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# ---------- rules: each one only looks at two adjacent gates ----------
# return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# module level: gates with an exact inverse
SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "mcx", "swap"}

def _inverse(gate: Q_Data) -> Optional[Q_Data]:
    name = gate.gate_name
    if name in SELF_INVERSE_ALL:
        return gate
    if name in PARTNERS:                                   # t<->tdg, s<->sdg
        return replace(gate, gate_name=PARTNERS[name])
    if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
        return replace(gate, params=[-gate.params[0]])
    return None                                            # unknown: never treated as compute/uncompute

def _same_qubits(a: Q_Data, b: Q_Data) -> bool:
    if a.qbits_index == b.qbits_index:
        return True
    return a.gate_name in SYMMETRIC and sorted(a.qbits_index) == sorted(b.qbits_index)

def _same_gate(a: Q_Data, b: Q_Data) -> bool:
    return (a.gate_name == b.gate_name
            and _same_qubits(a, b)
            and len(a.params) == len(b.params)
            and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(a.params, b.params)))

def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
    inv = _inverse(a)
    return inv is not None and _same_gate(inv, b)

def _key(gate: Q_Data) -> tuple:
    """Hashable fingerprint of a gate, used as a cheap pre-check before the exact comparison."""
    qubits = tuple(sorted(gate.qbits_index)) if gate.gate_name in SYMMETRIC else tuple(gate.qbits_index)
    return (gate.gate_name, qubits, tuple(round(p, 6) for p in gate.params))


# ---------- commutation: lets U and U^dagger match when gates can be reordered ----------
# On each qubit a gate acts "along" one axis: Z (diagonal / control), X or Y.
# Two gates commute if on every qubit they share they act along the same axis
# (e.g. two CNOTs with the same target, or a CNOT control and a Z/T/S gate).
# This is only a sufficient condition: anything unknown is treated as "does not commute".
_SINGLE_AXIS = {
    "x": "X", "rx": "X",
    "y": "Y", "ry": "Y",
    "z": "Z", "s": "Z", "sdg": "Z", "t": "Z", "tdg": "Z", "p": "Z", "rz": "Z",
}
_CONTROLLED_AXES = {            # axis per qubit, controls first (as in qbits_index)
    "cx": ("Z", "X"), "cy": ("Z", "Y"), "cz": ("Z", "Z"),
    "ccx": ("Z", "Z", "X"), "mcx": ("Z", "Z", "Z", "X"),
}

def _axes(gate: Q_Data) -> Optional[dict]:
    axes = ((_SINGLE_AXIS[gate.gate_name],) if gate.gate_name in _SINGLE_AXIS
            else _CONTROLLED_AXES.get(gate.gate_name))
    if axes is None or len(axes) != len(gate.qbits_index):
        return None
    return dict(zip(gate.qbits_index, axes))

def _commutes(a: Q_Data, b: Q_Data) -> bool:
    shared = set(a.qbits_index) & set(b.qbits_index)
    if not shared:
        return True
    ax_a, ax_b = _axes(a), _axes(b)
    return ax_a is not None and ax_b is not None and all(ax_a[q] == ax_b[q] for q in shared)

def _reorders_to(target: List[Q_Data], seq: List[Q_Data]) -> bool:
    """True if `seq` can be turned into `target` only by swapping neighbouring gates that commute."""
    remaining = list(seq)
    for t in target:
        for i, g in enumerate(remaining):
            # g can be moved to the front only if it commutes with everything before it
            if _same_gate(g, t) and all(_commutes(remaining[j], g) for j in range(i)):
                del remaining[i]
                break
        else:
            return False
    return not remaining

def _is_inverse_block(compute: List[Q_Data], uncompute: List[Q_Data]) -> bool:
    """True if `uncompute` is the inverse of `compute`, up to reordering commuting gates."""
    inverse = [_inverse(g) for g in reversed(compute)]
    return (len(compute) == len(uncompute)
            and all(g is not None for g in inverse)
            and _reorders_to(inverse, uncompute))

def self_inverse_rule(prev: Q_Data, gate: Q_Data):
    if (gate.gate_name in SELF_INVERSE
            and prev.gate_name == gate.gate_name
            and _same_qubits(prev, gate)):
        return CANCEL
    return None


def partner_rule(prev: Q_Data, gate: Q_Data):
    if (PARTNERS.get(gate.gate_name) == prev.gate_name
            and prev.qbits_index == gate.qbits_index):
        return CANCEL
    return None


def rotation_rule(prev: Q_Data, gate: Q_Data):
    period = ROTATION_PERIOD.get(gate.gate_name)
    if (period is None
            or prev.gate_name != gate.gate_name
            or prev.qbits_index != gate.qbits_index
            or len(gate.params) != 1
            or len(prev.params) != 1):
        return None
    total = prev.params[0] + gate.params[0]
    if math.isclose(math.remainder(total, period), 0.0, abs_tol=1e-9):
        return CANCEL
    return replace(prev, params=[total])


class Optmize:
    _RULES: tuple = (self_inverse_rule, partner_rule, rotation_rule)
    # True: controlled gates whose Qiskit name does not exist (ct, ctdg, ccy, cch) are written
    # with gates Qiskit does have. Set to False to get the old names back.
    QISKIT_NAMES: bool = True

    def __init__(self):
        self.removed = 0

    # ---------- the only public entry point ----------
    def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
        self.removed = 0
        for g in gates:
            self._validate(g, total_qbits)

        current = self._simplify(list(gates), total_qbits)

        logger.info("total number of gates merged/cancelled %d", self.removed)
        skip = self._find_uncontrolled(current)
        return self._assemble(current, skip, total_qbits)

    # ---------- run all rules again and again until nothing changes ----------
    def _simplify(self, gates: List[Q_Data], total_qbits: int) -> List[Q_Data]:
        while True:
            before = self.removed
            for rule in self._RULES:
                gates = self._apply_rule(gates, total_qbits, rule)
            if self.removed == before:          # a whole sweep changed nothing
                return gates

    # ---------- build the result: controlled gates, written with names Qiskit knows ----------
    def _assemble(self, gates: List[Q_Data], skip: set, total_qbits: int) -> List[Q_Data]:
        result: List[Q_Data] = []
        for i, g in enumerate(gates):
            if i in skip:
                result.append(g)
            else:
                result.extend(self._qiskit_safe(self._controlled(g, total_qbits)))
        return result

    def _qiskit_safe(self, gate: Q_Data) -> List[Q_Data]:
        """Controlled t/tdg/cy/ch have no Qiskit name (ct, ctdg, ccy, cch). Rewrite them exactly,
        global phase included, with gates that do exist. Anything else is returned unchanged."""
        if not self.QISKIT_NAMES:
            return [gate]
        qubits, target = list(gate.qbits_index), gate.qbits_index[-1]
        match gate.gate_name:
            case 'ct':                                   # controlled T  = controlled phase(pi/4)
                return [Q_Data(gate_name='cp', qbits_index=qubits, params=[math.pi / 4])]
            case 'ctdg':
                return [Q_Data(gate_name='cp', qbits_index=qubits, params=[-math.pi / 4])]
            case 'ccy':                                  # Y = S X Sdg  ->  Sdg, ccx, S on the target
                return [Q_Data(gate_name='sdg', qbits_index=[target], params=[]),
                        Q_Data(gate_name='ccx', qbits_index=qubits, params=[]),
                        Q_Data(gate_name='s', qbits_index=[target], params=[])]
            case 'cch':                                  # H = Ry(pi/4) Z Ry(-pi/4)
                return [Q_Data(gate_name='ry', qbits_index=[target], params=[-math.pi / 4]),
                        Q_Data(gate_name='ccz', qbits_index=qubits, params=[]),
                        Q_Data(gate_name='ry', qbits_index=[target], params=[math.pi / 4])]
        return [gate]
    # ---------- generic pass: shared by every rule ----------
    def _apply_rule(self, gates: List[Q_Data], total_qbits: int, rule: Rule) -> List[Q_Data]:
        result: List[Optional[Q_Data]] = []
        on_qbits = [[] for _ in range(total_qbits)]

        for gate in gates:
            stack = [on_qbits[q] for q in gate.qbits_index]
            tops = {s[-1] if s else None for s in stack}
            prev = next(iter(tops)) if len(tops) == 1 else None

            if prev is not None:
                outcome = rule(result[prev], gate)
                if outcome is CANCEL:
                    result[prev] = None
                    for s in stack:
                        s.pop()
                    self.removed += 2
                    continue
                if outcome is not None:
                    result[prev] = outcome
                    self.removed += 1
                    continue

            result.append(gate)
            for s in stack:
                s.append(len(result) - 1)

        return [g for g in result if g is not None]

    # ---------- control step, separate from optimization ----------
    def _controlled(self, gate: Q_Data, total_qbits: int) -> Q_Data:
        control_gate = self.add_control(gate)
        control_gate.qbits_index.insert(0, total_qbits)
        return control_gate
   
    def _validate(self, gate: Q_Data, total_qbits: int) -> None:
        if not gate.qbits_index:
            raise ValueError(f"Gate {gate.gate_name} has no qubits")
        for q in gate.qbits_index:
            if not 0 <= q < total_qbits:
                raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            
   

    def add_control(self,q: Q_Data) -> Q_Data:
            match q.gate_name:
                case 'x':   new_name = 'cx'
                case 'y':   new_name = 'cy'
                case 'z':   new_name = 'cz'
                case 'h':   new_name = 'ch'
                case 'cx':  new_name = 'ccx'
                case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
                case 'mcx': new_name = 'mcx'   # already multi-controlled: one more control is
                                               # added in _controlled, so it just gets one qubit longer
                case _:
                    # generic fallback: let Qiskit work out the controlled gate
                    mapping = get_standard_gate_name_mapping()
                    if q.gate_name not in mapping:
                        raise UnknownGateError(f"Cannot add a control to unknown gate '{q.gate_name}'")
                    new_name = mapping[q.gate_name].control(1).name
            return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

    def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3,
                           search_width: int = 16) -> set:
        """Indices of gates that belong to a compute / uncompute block and need no control.

        Idea:  controlled(U; A; U^dagger) == U; controlled(A); U^dagger   when U^dagger undoes U.

        Three things make this more than a plain mirror search:
          * U and U^dagger need not sit right next to the action. Gates in between can be
            skipped (they stay controlled) as long as the block's gates can be moved past them,
            i.e. they act on other qubits or commute. See _gather.
          * U^dagger may list its gates in a different order if they commute.
          * Blocks can be nested. Once a block is found it is collapsed into one placeholder
            gate and the search runs again, so an outer block can have an inner block inside
            its action: controlled(V; B; V^dagger) == V; controlled(B); V^dagger.
        """
        items = [(g, [i]) for i, g in enumerate(gates)]     # (gate or placeholder, original indices)
        uncontrolled: set = set()

        for _ in range(len(gates) + 1):
            blocks = self._select_blocks(items, max_action_len, search_width)
            if not blocks:
                break
            for lo, hi, left, right in blocks:
                for i in left + right:
                    uncontrolled.update(items[i][1])
                logger.info("compute/uncompute block (gates %d..%d): %d gates left uncontrolled",
                            items[lo][1][0], items[hi][1][-1], len(left) + len(right))
            # collapse each chosen block (right-most first so the indices stay valid)
            for lo, hi, _l, _r in sorted(blocks, key=lambda b: -b[0]):
                span = items[lo:hi + 1]
                qubits = sorted({q for g, _ in span for q in g.qbits_index})
                origins = [o for _, os in span for o in os]
                items[lo:hi + 1] = [(Q_Data(gate_name=_MACRO, qbits_index=qubits, params=[]), origins)]
        return uncontrolled

    def _select_blocks(self, items: list, max_action_len: int, search_width: int) -> list:
        """One round: candidate blocks, biggest first, no two overlapping.
        Returns (first index, last index, compute indices, uncompute indices) per block."""
        n = len(items)
        candidates = []                       # (size, action start, compute idx, uncompute idx)

        for a in range(1, n):
            for length in range(1, max_action_len + 1):
                b = a + length                # action = items[a:b]
                if b >= n:
                    break
                # (1a) plain mirror: items[a-1-i] undone by items[b+i], as far as it goes
                k = 0
                while (a - 1 - k >= 0 and b + k < n
                       and _is_inverse(items[a - 1 - k][0], items[b + k][0])):
                    k += 1
                if k:
                    candidates.append((k, a, list(range(a - k, a)), list(range(b, b + k))))
                # (1b) same idea, but the uncompute part may list its gates in another order.
                #      Cheap multiset check first; the exact (commuting) check only if it passes.
                balance: dict = {}
                for k in range(1, min(a, n - b, search_width) + 1):
                    inv = _inverse(items[a - k][0])
                    if inv is None:
                        break                 # compute part would contain a gate we cannot invert
                    for key, delta in ((_key(inv), 1), (_key(items[b + k - 1][0]), -1)):
                        balance[key] = balance.get(key, 0) + delta
                        if balance[key] == 0:
                            del balance[key]
                    if not balance and _is_inverse_block([g for g, _ in items[a - k:a]],
                                                         [g for g, _ in items[b:b + k]]):
                        candidates.append((k, a, list(range(a - k, a)), list(range(b, b + k))))
                # (2) the same, but with other gates in between that the block can be moved past
                found = self._gather(items, a, b, search_width)
                if found:
                    candidates.append((len(found[0]), a, found[0], found[1]))

        candidates.sort(key=lambda c: (-c[0], c[1]))
        taken = [False] * n
        chosen = []
        for _k, _a, left, right in candidates:
            lo, hi = left[0], right[-1]
            if any(taken[lo:hi + 1]):
                continue
            taken[lo:hi + 1] = [True] * (hi - lo + 1)
            chosen.append((lo, hi, left, right))
        return chosen

    def _gather(self, items: list, a: int, b: int, width: int):
        """For the action items[a:b], collect gates before it (left) and after it (right) so that
        right is the inverse of left, up to commuting. A gate of `left` has to be moved right up
        to the action, so it must commute with every gate that is skipped in between; the same
        goes for `right`, moved left. Returns (left indices, right indices) or None."""
        n = len(items)
        lo, hi = max(0, a - width), min(n, b + width)
        allow_left = {i for i in range(lo, a) if _inverse(items[i][0]) is not None}
        allow_right = {j for j in range(b, hi) if _inverse(items[j][0]) is not None}

        # nothing to do unless some gate on the left has its inverse somewhere on the right
        wanted = {_key(_inverse(items[i][0])) for i in allow_left}
        if not any(_key(items[j][0]) in wanted for j in allow_right):
            return None

        while allow_left and allow_right:
            left, skipped = [], []
            for i in range(a - 1, lo - 1, -1):                 # walk away from the action
                g = items[i][0]
                if i in allow_left and all(_commutes(g, s) for s in skipped):
                    left.append(i)
                else:
                    skipped.append(g)
            right, skipped = [], []
            for j in range(b, hi):
                g = items[j][0]
                if j in allow_right and all(_commutes(g, s) for s in skipped):
                    right.append(j)
                else:
                    skipped.append(g)
            if not left or not right:
                return None

            # pair every `left` gate with its inverse among `right` (order only up to commuting)
            remaining = list(right)
            unmatched_left = []
            for i in left:                                     # left is nearest-to-action first
                want = _inverse(items[i][0])
                for pos, j in enumerate(remaining):
                    if (_same_gate(items[j][0], want)
                            and all(_commutes(items[remaining[m]][0], items[j][0]) for m in range(pos))):
                        del remaining[pos]
                        break
                else:
                    unmatched_left.append(i)

            if not unmatched_left and not remaining:
                left.sort()
                if _is_inverse_block([items[i][0] for i in left], [items[j][0] for j in right]):
                    return left, right
                return None                                    # safety net: never trust a bad match
            allow_left -= set(unmatched_left)                  # these become skipped gates
            allow_right -= set(remaining)
        return None

# import logging
# import math
# from dataclasses import replace
# from typing import Callable, List, Optional, Union

# from qiskit.circuit.library import get_standard_gate_name_mapping
# from quantum_api_project.model.Q_gate import Q_Data

# logger = logging.getLogger(__name__)

# class UnknownGateError(ValueError, KeyError):
#     """Gate has no known controlled version. Still a KeyError (what the old code raised)
#     so existing `except KeyError` handlers keep working."""
#     def __str__(self):
#         return Exception.__str__(self)


# CANCEL = object()   # sentinel: "remove both gates"
# Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

# SELF_INVERSE = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "mcx", "swap"}
# SYMMETRIC = {"cz", "swap"}          # same gate whichever way round the two qubits are listed
# _MACRO = "__macro__"                # placeholder for an already-resolved block (see _find_uncontrolled)
# PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# # a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# # which turns into a real phase once the gate is controlled)
# ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# # ---------- rules: each one only looks at two adjacent gates ----------
# # return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# # module level: gates with an exact inverse
# SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "mcx", "swap"}

# def _inverse(gate: Q_Data) -> Optional[Q_Data]:
#     name = gate.gate_name
#     if name in SELF_INVERSE_ALL:
#         return gate
#     if name in PARTNERS:                                   # t<->tdg, s<->sdg
#         return replace(gate, gate_name=PARTNERS[name])
#     if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
#         return replace(gate, params=[-gate.params[0]])
#     return None                                            # unknown: never treated as compute/uncompute

# def _same_qubits(a: Q_Data, b: Q_Data) -> bool:
#     if a.qbits_index == b.qbits_index:
#         return True
#     return a.gate_name in SYMMETRIC and sorted(a.qbits_index) == sorted(b.qbits_index)

# def _same_gate(a: Q_Data, b: Q_Data) -> bool:
#     return (a.gate_name == b.gate_name
#             and _same_qubits(a, b)
#             and len(a.params) == len(b.params)
#             and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(a.params, b.params)))

# def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
#     inv = _inverse(a)
#     return inv is not None and _same_gate(inv, b)


# # ---------- commutation: lets U and U^dagger match when gates can be reordered ----------
# # On each qubit a gate acts "along" one axis: Z (diagonal / control), X or Y.
# # Two gates commute if on every qubit they share they act along the same axis
# # (e.g. two CNOTs with the same target, or a CNOT control and a Z/T/S gate).
# # This is only a sufficient condition: anything unknown is treated as "does not commute".
# _SINGLE_AXIS = {
#     "x": "X", "rx": "X",
#     "y": "Y", "ry": "Y",
#     "z": "Z", "s": "Z", "sdg": "Z", "t": "Z", "tdg": "Z", "p": "Z", "rz": "Z",
# }
# _CONTROLLED_AXES = {            # axis per qubit, controls first (as in qbits_index)
#     "cx": ("Z", "X"), "cy": ("Z", "Y"), "cz": ("Z", "Z"),
#     "ccx": ("Z", "Z", "X"), "mcx": ("Z", "Z", "Z", "X"),
# }

# def _axes(gate: Q_Data) -> Optional[dict]:
#     axes = ((_SINGLE_AXIS[gate.gate_name],) if gate.gate_name in _SINGLE_AXIS
#             else _CONTROLLED_AXES.get(gate.gate_name))
#     if axes is None or len(axes) != len(gate.qbits_index):
#         return None
#     return dict(zip(gate.qbits_index, axes))

# def _commutes(a: Q_Data, b: Q_Data) -> bool:
#     shared = set(a.qbits_index) & set(b.qbits_index)
#     if not shared:
#         return True
#     ax_a, ax_b = _axes(a), _axes(b)
#     return ax_a is not None and ax_b is not None and all(ax_a[q] == ax_b[q] for q in shared)

# def _reorders_to(target: List[Q_Data], seq: List[Q_Data]) -> bool:
#     """True if `seq` can be turned into `target` only by swapping neighbouring gates that commute."""
#     remaining = list(seq)
#     for t in target:
#         for i, g in enumerate(remaining):
#             # g can be moved to the front only if it commutes with everything before it
#             if _same_gate(g, t) and all(_commutes(remaining[j], g) for j in range(i)):
#                 del remaining[i]
#                 break
#         else:
#             return False
#     return not remaining

# def _is_inverse_block(compute: List[Q_Data], uncompute: List[Q_Data]) -> bool:
#     """True if `uncompute` is the inverse of `compute`, up to reordering commuting gates."""
#     inverse = [_inverse(g) for g in reversed(compute)]
#     return (len(compute) == len(uncompute)
#             and all(g is not None for g in inverse)
#             and _reorders_to(inverse, uncompute))

# def self_inverse_rule(prev: Q_Data, gate: Q_Data):
#     if (gate.gate_name in SELF_INVERSE
#             and prev.gate_name == gate.gate_name
#             and _same_qubits(prev, gate)):
#         return CANCEL
#     return None


# def partner_rule(prev: Q_Data, gate: Q_Data):
#     if (PARTNERS.get(gate.gate_name) == prev.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def rotation_rule(prev: Q_Data, gate: Q_Data):
#     period = ROTATION_PERIOD.get(gate.gate_name)
#     if (period is None
#             or prev.gate_name != gate.gate_name
#             or prev.qbits_index != gate.qbits_index
#             or len(gate.params) != 1
#             or len(prev.params) != 1):
#         return None
#     total = prev.params[0] + gate.params[0]
#     if math.isclose(math.remainder(total, period), 0.0, abs_tol=1e-9):
#         return CANCEL
#     return replace(prev, params=[total])


# class Optmize:
#     _RULES: tuple = (self_inverse_rule, partner_rule, rotation_rule)
#     # True: controlled gates whose Qiskit name does not exist (ct, ctdg, ccy, cch) are written
#     # with gates Qiskit does have. Set to False to get the old names back.
#     QISKIT_NAMES: bool = True

#     def __init__(self):
#         self.removed = 0

#     # ---------- the only public entry point ----------
#     def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
#         self.removed = 0
#         for g in gates:
#             self._validate(g, total_qbits)

#         current = self._simplify(list(gates), total_qbits)

#         logger.info("total number of gates merged/cancelled %d", self.removed)
#         skip = self._find_uncontrolled(current)
#         return self._assemble(current, skip, total_qbits)

#     # ---------- run all rules again and again until nothing changes ----------
#     def _simplify(self, gates: List[Q_Data], total_qbits: int) -> List[Q_Data]:
#         while True:
#             before = self.removed
#             for rule in self._RULES:
#                 gates = self._apply_rule(gates, total_qbits, rule)
#             if self.removed == before:          # a whole sweep changed nothing
#                 return gates

#     # ---------- build the result: controlled gates, written with names Qiskit knows ----------
#     def _assemble(self, gates: List[Q_Data], skip: set, total_qbits: int) -> List[Q_Data]:
#         result: List[Q_Data] = []
#         for i, g in enumerate(gates):
#             if i in skip:
#                 result.append(g)
#             else:
#                 result.extend(self._qiskit_safe(self._controlled(g, total_qbits)))
#         return result

#     def _qiskit_safe(self, gate: Q_Data) -> List[Q_Data]:
#         """Controlled t/tdg/cy/ch have no Qiskit name (ct, ctdg, ccy, cch). Rewrite them exactly,
#         global phase included, with gates that do exist. Anything else is returned unchanged."""
#         if not self.QISKIT_NAMES:
#             return [gate]
#         qubits, target = list(gate.qbits_index), gate.qbits_index[-1]
#         match gate.gate_name:
#             case 'ct':                                   # controlled T  = controlled phase(pi/4)
#                 return [Q_Data(gate_name='cp', qbits_index=qubits, params=[math.pi / 4])]
#             case 'ctdg':
#                 return [Q_Data(gate_name='cp', qbits_index=qubits, params=[-math.pi / 4])]
#             case 'ccy':                                  # Y = S X Sdg  ->  Sdg, ccx, S on the target
#                 return [Q_Data(gate_name='sdg', qbits_index=[target], params=[]),
#                         Q_Data(gate_name='ccx', qbits_index=qubits, params=[]),
#                         Q_Data(gate_name='s', qbits_index=[target], params=[])]
#             case 'cch':                                  # H = Ry(pi/4) Z Ry(-pi/4)
#                 return [Q_Data(gate_name='ry', qbits_index=[target], params=[-math.pi / 4]),
#                         Q_Data(gate_name='ccz', qbits_index=qubits, params=[]),
#                         Q_Data(gate_name='ry', qbits_index=[target], params=[math.pi / 4])]
#         return [gate]
#     # ---------- generic pass: shared by every rule ----------
#     def _apply_rule(self, gates: List[Q_Data], total_qbits: int, rule: Rule) -> List[Q_Data]:
#         result: List[Optional[Q_Data]] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for gate in gates:
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             if prev is not None:
#                 outcome = rule(result[prev], gate)
#                 if outcome is CANCEL:
#                     result[prev] = None
#                     for s in stack:
#                         s.pop()
#                     self.removed += 2
#                     continue
#                 if outcome is not None:
#                     result[prev] = outcome
#                     self.removed += 1
#                     continue

#             result.append(gate)
#             for s in stack:
#                 s.append(len(result) - 1)

#         return [g for g in result if g is not None]

#     # ---------- control step, separate from optimization ----------
#     def _controlled(self, gate: Q_Data, total_qbits: int) -> Q_Data:
#         control_gate = self.add_control(gate)
#         control_gate.qbits_index.insert(0, total_qbits)
#         return control_gate
   
#     def _validate(self, gate: Q_Data, total_qbits: int) -> None:
#         if not gate.qbits_index:
#             raise ValueError(f"Gate {gate.gate_name} has no qubits")
#         for q in gate.qbits_index:
#             if not 0 <= q < total_qbits:
#                 raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            
   

#     def add_control(self,q: Q_Data) -> Q_Data:
#             match q.gate_name:
#                 case 'x':   new_name = 'cx'
#                 case 'y':   new_name = 'cy'
#                 case 'z':   new_name = 'cz'
#                 case 'h':   new_name = 'ch'
#                 case 'cx':  new_name = 'ccx'
#                 case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
#                 case 'mcx': new_name = 'mcx'   # already multi-controlled: one more control is
#                                                # added in _controlled, so it just gets one qubit longer
#                 case _:
#                     # generic fallback: let Qiskit work out the controlled gate
#                     mapping = get_standard_gate_name_mapping()
#                     if q.gate_name not in mapping:
#                         raise UnknownGateError(f"Cannot add a control to unknown gate '{q.gate_name}'")
#                     new_name = mapping[q.gate_name].control(1).name
#             return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

#     def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3) -> set:
#         """Indices of gates that belong to a compute / uncompute block and need no control.

#         A block is  compute = gates[a-k:a],  action = gates[a:b],  uncompute = gates[b:b+k]
#         where `uncompute` is the inverse of `compute` (gates may be reordered if they commute).
#         k can be any size, so a compute part of several gates (as in U;A;U^dagger) works.
#         """
#         n = len(gates)
#         candidates = []                       # (size k of compute part, action start a, action end b)

#         for a in range(1, n):
#             for length in range(1, max_action_len + 1):
#                 b = a + length                # action = gates[a:b]
#                 if b >= n:
#                     break
#                 for k in range(1, min(a, n - b) + 1):
#                     if _inverse(gates[a - k]) is None:
#                         break                 # compute part would contain a gate we cannot invert
#                     if _is_inverse_block(gates[a - k:a], gates[b:b + k]):
#                         candidates.append((k, a, b))

#         # biggest blocks first, and blocks must not overlap
#         candidates.sort(key=lambda c: (-c[0], c[1]))
#         taken = [False] * n
#         uncontrolled = set()
#         for k, a, b in candidates:
#             lo, hi = a - k, b + k             # whole block = gates[lo:hi]
#             if any(taken[lo:hi]):
#                 continue
#             taken[lo:hi] = [True] * (hi - lo)
#             uncontrolled.update(range(lo, a))   # compute
#             uncontrolled.update(range(b, hi))   # uncompute
#             logger.info("compute/uncompute block %d..%d: only gates %d..%d are controlled",
#                         lo, hi - 1, a, b - 1)
#         return uncontrolled
# import logging
# import math
# from dataclasses import replace
# from typing import Callable, List, Optional, Union

# from qiskit.circuit.library import get_standard_gate_name_mapping
# from quantum_api_project.model.Q_gate import Q_Data

# logger = logging.getLogger(__name__)

# CANCEL = object()   # sentinel: "remove both gates"
# Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

# SELF_INVERSE = {"h", "x", "y", "z", "cx", "ccx", "mcx"}
# PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# # a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# # which turns into a real phase once the gate is controlled)
# ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# # ---------- rules: each one only looks at two adjacent gates ----------
# # return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# # module level: gates with an exact inverse
# SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "mcx", "swap"}

# def _inverse(gate: Q_Data) -> Optional[Q_Data]:
#     name = gate.gate_name
#     if name in SELF_INVERSE_ALL:
#         return gate
#     if name in PARTNERS:                                   # t<->tdg, s<->sdg
#         return replace(gate, gate_name=PARTNERS[name])
#     if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
#         return replace(gate, params=[-gate.params[0]])
#     return None                                            # unknown: never treated as compute/uncompute

# def _same_gate(a: Q_Data, b: Q_Data) -> bool:
#     return (a.gate_name == b.gate_name
#             and a.qbits_index == b.qbits_index
#             and len(a.params) == len(b.params)
#             and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(a.params, b.params)))

# def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
#     inv = _inverse(a)
#     return inv is not None and _same_gate(inv, b)


# # ---------- commutation: lets U and U^dagger match when gates can be reordered ----------
# # On each qubit a gate acts "along" one axis: Z (diagonal / control), X or Y.
# # Two gates commute if on every qubit they share they act along the same axis
# # (e.g. two CNOTs with the same target, or a CNOT control and a Z/T/S gate).
# # This is only a sufficient condition: anything unknown is treated as "does not commute".
# _SINGLE_AXIS = {
#     "x": "X", "rx": "X",
#     "y": "Y", "ry": "Y",
#     "z": "Z", "s": "Z", "sdg": "Z", "t": "Z", "tdg": "Z", "p": "Z", "rz": "Z",
# }
# _CONTROLLED_AXES = {            # axis per qubit, controls first (as in qbits_index)
#     "cx": ("Z", "X"), "cy": ("Z", "Y"), "cz": ("Z", "Z"),
#     "ccx": ("Z", "Z", "X"), "mcx": ("Z", "Z", "Z", "X"),
# }

# def _axes(gate: Q_Data) -> Optional[dict]:
#     axes = ((_SINGLE_AXIS[gate.gate_name],) if gate.gate_name in _SINGLE_AXIS
#             else _CONTROLLED_AXES.get(gate.gate_name))
#     if axes is None or len(axes) != len(gate.qbits_index):
#         return None
#     return dict(zip(gate.qbits_index, axes))

# def _commutes(a: Q_Data, b: Q_Data) -> bool:
#     shared = set(a.qbits_index) & set(b.qbits_index)
#     if not shared:
#         return True
#     ax_a, ax_b = _axes(a), _axes(b)
#     return ax_a is not None and ax_b is not None and all(ax_a[q] == ax_b[q] for q in shared)

# def _reorders_to(target: List[Q_Data], seq: List[Q_Data]) -> bool:
#     """True if `seq` can be turned into `target` only by swapping neighbouring gates that commute."""
#     remaining = list(seq)
#     for t in target:
#         for i, g in enumerate(remaining):
#             # g can be moved to the front only if it commutes with everything before it
#             if _same_gate(g, t) and all(_commutes(remaining[j], g) for j in range(i)):
#                 del remaining[i]
#                 break
#         else:
#             return False
#     return not remaining

# def _is_inverse_block(compute: List[Q_Data], uncompute: List[Q_Data]) -> bool:
#     """True if `uncompute` is the inverse of `compute`, up to reordering commuting gates."""
#     inverse = [_inverse(g) for g in reversed(compute)]
#     return (len(compute) == len(uncompute)
#             and all(g is not None for g in inverse)
#             and _reorders_to(inverse, uncompute))

# def self_inverse_rule(prev: Q_Data, gate: Q_Data):
#     if (gate.gate_name in SELF_INVERSE
#             and prev.gate_name == gate.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def partner_rule(prev: Q_Data, gate: Q_Data):
#     if (PARTNERS.get(gate.gate_name) == prev.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def rotation_rule(prev: Q_Data, gate: Q_Data):
#     period = ROTATION_PERIOD.get(gate.gate_name)
#     if (period is None
#             or prev.gate_name != gate.gate_name
#             or prev.qbits_index != gate.qbits_index
#             or len(gate.params) != 1
#             or len(prev.params) != 1):
#         return None
#     total = prev.params[0] + gate.params[0]
#     if math.isclose(math.remainder(total, period), 0.0, abs_tol=1e-9):
#         return CANCEL
#     return replace(prev, params=[total])


# class Optmize:
#     _RULES: tuple = (self_inverse_rule, partner_rule, rotation_rule)

#     def __init__(self):
#         self.removed = 0

#     # ---------- the only public entry point ----------
#     def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
#         self.removed = 0
#         for g in gates:
#             self._validate(g, total_qbits)

#         current = list(gates)
#         for rule in self._RULES:
#             current = self._apply_rule(current, total_qbits, rule)

#         logger.info("total number of gates merged/cancelled %d", self.removed)
#         skip = self._find_uncontrolled(current)
#         return [g if i in skip else self._controlled(g, total_qbits)
#                 for i, g in enumerate(current)]
#     # ---------- generic pass: shared by every rule ----------
#     def _apply_rule(self, gates: List[Q_Data], total_qbits: int, rule: Rule) -> List[Q_Data]:
#         result: List[Optional[Q_Data]] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for gate in gates:
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             if prev is not None:
#                 outcome = rule(result[prev], gate)
#                 if outcome is CANCEL:
#                     result[prev] = None
#                     for s in stack:
#                         s.pop()
#                     self.removed += 2
#                     continue
#                 if outcome is not None:
#                     result[prev] = outcome
#                     self.removed += 1
#                     continue

#             result.append(gate)
#             for s in stack:
#                 s.append(len(result) - 1)

#         return [g for g in result if g is not None]

#     # ---------- control step, separate from optimization ----------
#     def _controlled(self, gate: Q_Data, total_qbits: int) -> Q_Data:
#         control_gate = self.add_control(gate)
#         control_gate.qbits_index.insert(0, total_qbits)
#         return control_gate
   
#     def _validate(self, gate: Q_Data, total_qbits: int) -> None:
#         if not gate.qbits_index:
#             raise ValueError(f"Gate {gate.gate_name} has no qubits")
#         for q in gate.qbits_index:
#             if not 0 <= q < total_qbits:
#                 raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            
   

#     def add_control(self,q: Q_Data) -> Q_Data:
#             match q.gate_name:
#                 case 'x':   new_name = 'cx'
#                 case 'y':   new_name = 'cy'
#                 case 'z':   new_name = 'cz'
#                 case 'h':   new_name = 'ch'
#                 case 'cx':  new_name = 'ccx'
#                 case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
#                 case 'mcx': new_name = 'mcx'   # already multi-controlled: one more control is
#                                                # added in _controlled, so it just gets one qubit longer
#                 case _:
#                     # generic fallback: let Qiskit work out the controlled gate
#                     mapping = get_standard_gate_name_mapping()
#                     if q.gate_name not in mapping:
#                         raise ValueError(f"Cannot add a control to unknown gate '{q.gate_name}'")
#                     new_name = mapping[q.gate_name].control(1).name
#             return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

#     def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3) -> set:
#         """Indices of gates that belong to a compute / uncompute block and need no control.

#         A block is  compute = gates[a-k:a],  action = gates[a:b],  uncompute = gates[b:b+k]
#         where `uncompute` is the inverse of `compute` (gates may be reordered if they commute).
#         k can be any size, so a compute part of several gates (as in U;A;U^dagger) works.
#         """
#         n = len(gates)
#         candidates = []                       # (size k of compute part, action start a, action end b)

#         for a in range(1, n):
#             for length in range(1, max_action_len + 1):
#                 b = a + length                # action = gates[a:b]
#                 if b >= n:
#                     break
#                 for k in range(1, min(a, n - b) + 1):
#                     if _inverse(gates[a - k]) is None:
#                         break                 # compute part would contain a gate we cannot invert
#                     if _is_inverse_block(gates[a - k:a], gates[b:b + k]):
#                         candidates.append((k, a, b))

#         # biggest blocks first, and blocks must not overlap
#         candidates.sort(key=lambda c: (-c[0], c[1]))
#         taken = [False] * n
#         uncontrolled = set()
#         for k, a, b in candidates:
#             lo, hi = a - k, b + k             # whole block = gates[lo:hi]
#             if any(taken[lo:hi]):
#                 continue
#             taken[lo:hi] = [True] * (hi - lo)
#             uncontrolled.update(range(lo, a))   # compute
#             uncontrolled.update(range(b, hi))   # uncompute
#             logger.info("compute/uncompute block %d..%d: only gates %d..%d are controlled",
#                         lo, hi - 1, a, b - 1)
#         return uncontrolled

# import logging
# import math
# from dataclasses import replace
# from typing import Callable, List, Optional, Union

# from qiskit.circuit.library import get_standard_gate_name_mapping
# from quantum_api_project.model.Q_gate import Q_Data

# logger = logging.getLogger(__name__)

# CANCEL = object()   # sentinel: "remove both gates"
# Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

# SELF_INVERSE = {"h", "x", "y", "z", "cx", "ccx"}
# PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# # a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# # which turns into a real phase once the gate is controlled)
# ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# # ---------- rules: each one only looks at two adjacent gates ----------
# # return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# # module level: gates with an exact inverse
# SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "swap"}

# def _inverse(gate: Q_Data) -> Optional[Q_Data]:
#     name = gate.gate_name
#     if name in SELF_INVERSE_ALL:
#         return gate
#     if name in PARTNERS:                                   # t<->tdg, s<->sdg
#         return replace(gate, gate_name=PARTNERS[name])
#     if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
#         return replace(gate, params=[-gate.params[0]])
#     return None                                            # unknown: never treated as compute/uncompute

# def _same_gate(a: Q_Data, b: Q_Data) -> bool:
#     return (a.gate_name == b.gate_name
#             and a.qbits_index == b.qbits_index
#             and len(a.params) == len(b.params)
#             and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(a.params, b.params)))

# def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
#     inv = _inverse(a)
#     return inv is not None and _same_gate(inv, b)


# # ---------- commutation: lets U and U^dagger match when gates can be reordered ----------
# # On each qubit a gate acts "along" one axis: Z (diagonal / control), X or Y.
# # Two gates commute if on every qubit they share they act along the same axis
# # (e.g. two CNOTs with the same target, or a CNOT control and a Z/T/S gate).
# # This is only a sufficient condition: anything unknown is treated as "does not commute".
# _SINGLE_AXIS = {
#     "x": "X", "rx": "X",
#     "y": "Y", "ry": "Y",
#     "z": "Z", "s": "Z", "sdg": "Z", "t": "Z", "tdg": "Z", "p": "Z", "rz": "Z",
# }
# _CONTROLLED_AXES = {            # axis per qubit, controls first (as in qbits_index)
#     "cx": ("Z", "X"), "cy": ("Z", "Y"), "cz": ("Z", "Z"),
#     "ccx": ("Z", "Z", "X"), "mcx": ("Z", "Z", "Z", "X"),
# }

# def _axes(gate: Q_Data) -> Optional[dict]:
#     axes = ((_SINGLE_AXIS[gate.gate_name],) if gate.gate_name in _SINGLE_AXIS
#             else _CONTROLLED_AXES.get(gate.gate_name))
#     if axes is None or len(axes) != len(gate.qbits_index):
#         return None
#     return dict(zip(gate.qbits_index, axes))

# def _commutes(a: Q_Data, b: Q_Data) -> bool:
#     shared = set(a.qbits_index) & set(b.qbits_index)
#     if not shared:
#         return True
#     ax_a, ax_b = _axes(a), _axes(b)
#     return ax_a is not None and ax_b is not None and all(ax_a[q] == ax_b[q] for q in shared)

# def _reorders_to(target: List[Q_Data], seq: List[Q_Data]) -> bool:
#     """True if `seq` can be turned into `target` only by swapping neighbouring gates that commute."""
#     remaining = list(seq)
#     for t in target:
#         for i, g in enumerate(remaining):
#             # g can be moved to the front only if it commutes with everything before it
#             if _same_gate(g, t) and all(_commutes(remaining[j], g) for j in range(i)):
#                 del remaining[i]
#                 break
#         else:
#             return False
#     return not remaining

# def _is_inverse_block(compute: List[Q_Data], uncompute: List[Q_Data]) -> bool:
#     """True if `uncompute` is the inverse of `compute`, up to reordering commuting gates."""
#     inverse = [_inverse(g) for g in reversed(compute)]
#     return (len(compute) == len(uncompute)
#             and all(g is not None for g in inverse)
#             and _reorders_to(inverse, uncompute))

# def self_inverse_rule(prev: Q_Data, gate: Q_Data):
#     if (gate.gate_name in SELF_INVERSE
#             and prev.gate_name == gate.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def partner_rule(prev: Q_Data, gate: Q_Data):
#     if (PARTNERS.get(gate.gate_name) == prev.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def rotation_rule(prev: Q_Data, gate: Q_Data):
#     period = ROTATION_PERIOD.get(gate.gate_name)
#     if (period is None
#             or prev.gate_name != gate.gate_name
#             or prev.qbits_index != gate.qbits_index
#             or len(gate.params) != 1
#             or len(prev.params) != 1):
#         return None
#     total = prev.params[0] + gate.params[0]
#     if math.isclose(math.remainder(total, period), 0.0, abs_tol=1e-9):
#         return CANCEL
#     return replace(prev, params=[total])


# class Optmize:
#     _RULES: tuple = (self_inverse_rule, partner_rule, rotation_rule)

#     def __init__(self):
#         self.removed = 0

#     # ---------- the only public entry point ----------
#     def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
#         self.removed = 0
#         for g in gates:
#             self._validate(g, total_qbits)

#         current = list(gates)
#         for rule in self._RULES:
#             current = self._apply_rule(current, total_qbits, rule)

#         logger.info("total number of gates merged/cancelled %d", self.removed)
#         skip = self._find_uncontrolled(current)
#         return [g if i in skip else self._controlled(g, total_qbits)
#                 for i, g in enumerate(current)]
#     # ---------- generic pass: shared by every rule ----------
#     def _apply_rule(self, gates: List[Q_Data], total_qbits: int, rule: Rule) -> List[Q_Data]:
#         result: List[Optional[Q_Data]] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for gate in gates:
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             if prev is not None:
#                 outcome = rule(result[prev], gate)
#                 if outcome is CANCEL:
#                     result[prev] = None
#                     for s in stack:
#                         s.pop()
#                     self.removed += 2
#                     continue
#                 if outcome is not None:
#                     result[prev] = outcome
#                     self.removed += 1
#                     continue

#             result.append(gate)
#             for s in stack:
#                 s.append(len(result) - 1)

#         return [g for g in result if g is not None]

#     # ---------- control step, separate from optimization ----------
#     def _controlled(self, gate: Q_Data, total_qbits: int) -> Q_Data:
#         control_gate = self.add_control(gate)
#         control_gate.qbits_index.insert(0, total_qbits)
#         return control_gate
   
#     def _validate(self, gate: Q_Data, total_qbits: int) -> None:
#         if not gate.qbits_index:
#             raise ValueError(f"Gate {gate.gate_name} has no qubits")
#         for q in gate.qbits_index:
#             if not 0 <= q < total_qbits:
#                 raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            
   

#     def add_control(self,q: Q_Data) -> Q_Data:
#             match q.gate_name:
#                 case 'x':   new_name = 'cx'
#                 case 'y':   new_name = 'cy'
#                 case 'z':   new_name = 'cz'
#                 case 'h':   new_name = 'ch'
#                 case 'cx':  new_name = 'ccx'
#                 case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
#                 case _:
#                     # generic fallback: let Qiskit work out the controlled gate
#                     gate_cls = get_standard_gate_name_mapping()[q.gate_name]
#                     gate = gate_cls if not callable(gate_cls) else gate_cls
#                     new_name = gate.control(1).name
#             return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

#     def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3) -> set:
#         """Indices of gates that belong to a compute / uncompute block and need no control.

#         A block is  compute = gates[a-k:a],  action = gates[a:b],  uncompute = gates[b:b+k]
#         where `uncompute` is the inverse of `compute` (gates may be reordered if they commute).
#         k can be any size, so a compute part of several gates (as in U;A;U^dagger) works.
#         """
#         n = len(gates)
#         candidates = []                       # (size k of compute part, action start a, action end b)

#         for a in range(1, n):
#             for length in range(1, max_action_len + 1):
#                 b = a + length                # action = gates[a:b]
#                 if b >= n:
#                     break
#                 for k in range(1, min(a, n - b) + 1):
#                     if _inverse(gates[a - k]) is None:
#                         break                 # compute part would contain a gate we cannot invert
#                     if _is_inverse_block(gates[a - k:a], gates[b:b + k]):
#                         candidates.append((k, a, b))

#         # biggest blocks first, and blocks must not overlap
#         candidates.sort(key=lambda c: (-c[0], c[1]))
#         taken = [False] * n
#         uncontrolled = set()
#         for k, a, b in candidates:
#             lo, hi = a - k, b + k             # whole block = gates[lo:hi]
#             if any(taken[lo:hi]):
#                 continue
#             taken[lo:hi] = [True] * (hi - lo)
#             uncontrolled.update(range(lo, a))   # compute
#             uncontrolled.update(range(b, hi))   # uncompute
#             logger.info("compute/uncompute block %d..%d: only gates %d..%d are controlled",
#                         lo, hi - 1, a, b - 1)
#         return uncontrolled


# import logging
# import math
# from dataclasses import replace
# from typing import Callable, List, Optional, Union

# from qiskit.circuit.library import get_standard_gate_name_mapping
# from quantum_api_project.model.Q_gate import Q_Data

# logger = logging.getLogger(__name__)

# CANCEL = object()   # sentinel: "remove both gates"
# Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

# SELF_INVERSE = {"h", "x", "y", "z", "cx", "ccx"}
# PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# # a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# # which turns into a real phase once the gate is controlled)
# ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# # ---------- rules: each one only looks at two adjacent gates ----------
# # return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# # module level: gates with an exact inverse
# SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "swap"}

# def _inverse(gate: Q_Data) -> Optional[Q_Data]:
#     name = gate.gate_name
#     if name in SELF_INVERSE_ALL:
#         return gate
#     if name in PARTNERS:                                   # t<->tdg, s<->sdg
#         return replace(gate, gate_name=PARTNERS[name])
#     if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
#         return replace(gate, params=[-gate.params[0]])
#     return None                                            # unknown: never treated as compute/uncompute

# def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
#     inv = _inverse(a)
#     return (inv is not None
#             and inv.gate_name == b.gate_name
#             and inv.qbits_index == b.qbits_index
#             and len(inv.params) == len(b.params)
#             and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(inv.params, b.params)))

# def self_inverse_rule(prev: Q_Data, gate: Q_Data):
#     if (gate.gate_name in SELF_INVERSE
#             and prev.gate_name == gate.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def partner_rule(prev: Q_Data, gate: Q_Data):
#     if (PARTNERS.get(gate.gate_name) == prev.gate_name
#             and prev.qbits_index == gate.qbits_index):
#         return CANCEL
#     return None


# def rotation_rule(prev: Q_Data, gate: Q_Data):
#     period = ROTATION_PERIOD.get(gate.gate_name)
#     if (period is None
#             or prev.gate_name != gate.gate_name
#             or prev.qbits_index != gate.qbits_index
#             or len(gate.params) != 1
#             or len(prev.params) != 1):
#         return None
#     total = prev.params[0] + gate.params[0]
#     if math.isclose(math.remainder(total, period), 0.0, abs_tol=1e-9):
#         return CANCEL
#     return replace(prev, params=[total])


# class Optmize:
#     _RULES: tuple = (self_inverse_rule, partner_rule, rotation_rule)

#     def __init__(self):
#         self.removed = 0

#     # ---------- the only public entry point ----------
#     def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
#         self.removed = 0
#         for g in gates:
#             self._validate(g, total_qbits)

#         current = list(gates)
#         for rule in self._RULES:
#             current = self._apply_rule(current, total_qbits, rule)

#         logger.info("total number of gates merged/cancelled %d", self.removed)
#         skip = self._find_uncontrolled(current)
#         return [g if i in skip else self._controlled(g, total_qbits)
#                 for i, g in enumerate(current)]
#     # ---------- generic pass: shared by every rule ----------
#     def _apply_rule(self, gates: List[Q_Data], total_qbits: int, rule: Rule) -> List[Q_Data]:
#         result: List[Optional[Q_Data]] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for gate in gates:
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             if prev is not None:
#                 outcome = rule(result[prev], gate)
#                 if outcome is CANCEL:
#                     result[prev] = None
#                     for s in stack:
#                         s.pop()
#                     self.removed += 2
#                     continue
#                 if outcome is not None:
#                     result[prev] = outcome
#                     self.removed += 1
#                     continue

#             result.append(gate)
#             for s in stack:
#                 s.append(len(result) - 1)

#         return [g for g in result if g is not None]

#     # ---------- control step, separate from optimization ----------
#     def _controlled(self, gate: Q_Data, total_qbits: int) -> Q_Data:
#         control_gate = self.add_control(gate)
#         control_gate.qbits_index.insert(0, total_qbits)
#         return control_gate
   
#     def _validate(self, gate: Q_Data, total_qbits: int) -> None:
#         if not gate.qbits_index:
#             raise ValueError(f"Gate {gate.gate_name} has no qubits")
#         for q in gate.qbits_index:
#             if not 0 <= q < total_qbits:
#                 raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            
   

#     def add_control(self,q: Q_Data) -> Q_Data:
#             match q.gate_name:
#                 case 'x':   new_name = 'cx'
#                 case 'y':   new_name = 'cy'
#                 case 'z':   new_name = 'cz'
#                 case 'h':   new_name = 'ch'
#                 case 'cx':  new_name = 'ccx'
#                 case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
#                 case _:
#                     # generic fallback: let Qiskit work out the controlled gate
#                     gate_cls = get_standard_gate_name_mapping()[q.gate_name]
#                     gate = gate_cls if not callable(gate_cls) else gate_cls
#                     new_name = gate.control(1).name
#             return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

#     def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3) -> set:
#         """Indices of gates that belong to a compute / uncompute block and need no control."""
#         n = len(gates)
#         candidates = []                       # (depth k, action start a, action end b)

#         for a in range(1, n):
#             for length in range(1, max_action_len + 1):
#                 b = a + length                # action = gates[a:b]
#                 if b >= n:
#                     break
#                 k = 0                         # how far the mirror goes outward
#                 while (a - 1 - k >= 0 and b + k < n
#                        and _is_inverse(gates[a - 1 - k], gates[b + k])):
#                     k += 1
#                 if k:
#                     candidates.append((k, a, b))

#         # biggest blocks first, and blocks must not overlap
#         candidates.sort(key=lambda c: (-c[0], c[1]))
#         taken = [False] * n
#         uncontrolled = set()
#         for k, a, b in candidates:
#             lo, hi = a - k, b + k             # whole block = gates[lo:hi]
#             if any(taken[lo:hi]):
#                 continue
#             taken[lo:hi] = [True] * (hi - lo)
#             uncontrolled.update(range(lo, a))   # compute
#             uncontrolled.update(range(b, hi))   # uncompute
#             logger.info("compute/uncompute block %d..%d: only gates %d..%d are controlled",
#                         lo, hi - 1, a, b - 1)
        return uncontrolled


# 
########################################################################################################################
# from typing import List
# from quantum_api_project.model.Q_gate import Q_Data
# from typing import Optional
# import math
# import logging
# logger = logging.getLogger(__name__)
# from dataclasses import replace
# from dataclasses import dataclass, field
# from qiskit.circuit.library import get_standard_gate_name_mapping


# # INVERSE_MAP = {
# #     # Self-Inverse Gates (G * G = I)
# #     "h": "h",
# #     "x": "x",
# #     "y": "y",
# #     "z": "z",
# #     "cx": "cx",
# #     "ccx": "ccx",
# # }

# ##This method will cancel the Self inverse gate

# class Optmize:
#     _THE_INVERSE_LIST=["h","x", "y","z","cx","ccx"]
#     needs_control: bool = True
#     # optmized: list[Q_Data]=[]
#     # # result : list[Q_Data]
#     # removed =0
#     def __init__(self):
#         self.optmized: List[Q_Data] = []
#         self.removed = 0
#         self.needs_control: List[bool] = []
#         self.paired: List[bool] = [] 

#     # def optmize_quantum_gate(self, total_qbits:int, gates:List[Q_Data]):   
#     #     self.removed = 0
#     #     self.optmized: List[Q_Data] = []
#     #     needs_control: List[bool] = []
#     #     result: List[Optional[Q_Data]] = []                
#     #     on_qbits =[[] for _ in range(total_qbits)]
#     #     for i, gate in enumerate(gates):
#     #          self._validate(gate, total_qbits)  
#     #          stack=[on_qbits[q] for q in gate.qbits_index]
             
             
#     #          tops ={s[-1] if s else None for s in stack}
#     #          prev = next(iter(tops)) if len(tops) == 1 else None 
            
#     #          if(  gate.gate_name in self._THE_INVERSE_LIST
#     #               and prev is not None
#     #               and result[prev].gate_name==gate.gate_name
#     #               and result[prev].qbits_index==gate.qbits_index

#     #          ):
#     #                  result [prev]=None
#     #                  for s in stack:
#     #                     needs_control[prev] = False
#     #                     logger.warning("gate %s on %s sums to %s: no control added",
#     #                             gate.gate_name, gate.qbits_index, angle_sum)
                        
#     #                  self.removed += 2
#     #          else:
#     #             result.append(gate)
#     #             for s in stack:
#     #                 s.append(len(result)-1)

#     #     self.optmized= [g for g in result if g is not None]
#     #     # return self.optmized
#     #     return self.matching_Partner_Pairs(self.optmized,total_qbits)
         

#     def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]):
#             self.removed = 0
#             self.optmized = []
#             self.needs_control = []
#             self.paired = []

#             result: List[Q_Data] = []
#             on_qbits = [[] for _ in range(total_qbits)]

#             for gate in gates:
#                 self._validate(gate, total_qbits)
#                 stack = [on_qbits[q] for q in gate.qbits_index]
#                 tops = {s[-1] if s else None for s in stack}
#                 prev = next(iter(tops)) if len(tops) == 1 else None

#                 is_pair = (gate.gate_name in self._THE_INVERSE_LIST
#                         and prev is not None
#                         and not self.paired[prev]
#                         and result[prev].gate_name == gate.gate_name
#                         and result[prev].qbits_index == gate.qbits_index)

#                 result.append(gate)                      # the gate is always kept

#                 if is_pair:
#                     logger.info("gate %s on %s cancels with the previous one: no control added",
#                                 gate.gate_name, gate.qbits_index)
#                     self.needs_control[prev] = False     # first gate of the pair
#                     self.paired[prev] = True
#                     self.needs_control.append(False)     # second gate of the pair
#                     self.paired.append(True)
#                     self.removed += 2
#                 else:
#                     self.needs_control.append(True)
#                     self.paired.append(False)

#                 for s in stack:                          # every gate goes on the stacks
#                     s.append(len(result) - 1)

#             self.optmized = result
#             return self.matching_Partner_Pairs(self.optmized, total_qbits)
            

#     def matching_Partner_Pairs(self, gates: List[Q_Data], total_qbits: int):
#         pairs_map = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}

#         in_flags = self.needs_control          # flags from stage 1
#         self.needs_control = []
#         self.paired = []

#         result: List[Q_Data] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for i, gate in enumerate(gates):
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             is_pair = (gate.gate_name in pairs_map
#                     and prev is not None
#                     and not self.paired[prev]
#                     and pairs_map.get(result[prev].gate_name) == gate.gate_name
#                     and result[prev].qbits_index == gate.qbits_index)

#             result.append(gate)
#             if is_pair:
#                 logger.warning("gate %s on %s cancels with the previous one: no control added",
#                             gate.gate_name, gate.qbits_index)
#                 self.needs_control[prev] = False
#                 self.paired[prev] = True
#                 self.needs_control.append(False)
#                 self.paired.append(True)
#                 self.removed += 2
#             else:
#                 self.needs_control.append(in_flags[i])
#                 self.paired.append(False)

#             for s in stack:
#                 s.append(len(result) - 1)

#         self.optmized = result
#         return self.optmizing_rotational_gates(self.optmized, total_qbits)
        
#     # def optmizing_rotational_gates(self,gates:List[Q_Data],total_qbits:int):          
#     #       ROTATION_GATES = {"rx":"rx", 
#     #                         "ry":"ry", 
#     #                         "rz":"rz", 
#     #                         "p":"p"}



#     #       self.optmized: List[Q_Data] = []

#     #       result: List[Optional[Q_Data]] = []                
#     #       on_qbits =[[] for _ in range(total_qbits)]
#     #       for i, gate in enumerate(gates):
#     #          gate.gate_name
#     #          gate.qbits_index[0]
#     #          stack=[on_qbits[q] for q in gate.qbits_index]
             
#     #          tops ={s[-1] if s else None for s in stack}
#     #          prev = next(iter(tops)) if len(tops) == 1 else None 
            
#     #          if(  gate.gate_name in ROTATION_GATES
#     #               and prev is not None
#     #               and ROTATION_GATES.get(result[prev].gate_name)==gate.gate_name
#     #               and result[prev].qbits_index==gate.qbits_index
#     #               and len(gate.params)==1
#     #               and len(result[prev].params)==1


#     #          ):
#     #                  angle_sum =result[prev].params[0]+gate.params[0]
                    
#     #                  if math.isclose(math.remainder(angle_sum,2*math.pi),0.0, abs_tol=1e-9):
#     #                     result [prev]=None
#     #                     for s in stack:
#     #                         s.pop()
#     #                     self.removed += 2
#     #                  else:
#     #                     result[prev]=replace(result[prev], params=[angle_sum])
#     #                     self.removed+=1
#     #                  continue
#     #          print(f"gate that needs c:: {gate}")
#     #          control_gate=self.add_control(gate)
#     #          control_gate.qbits_index.insert(0,total_qbits)
#     #          print(f"gate that needs c:: {control_gate}")
#     #         #  gate.qbits_index.append(5)
#     #          result.append(control_gate)
#     #          for s in stack:
#     #                s.append(len(result)-1)
#     #       print(f"total number of gate removed {self.removed}")
#     #       self.optmized= [g for g in result if g is not None]
#     #       return self.optmized 

#     def optmizing_rotational_gates(self, gates: List[Q_Data], total_qbits: int):
#         ROTATION_GATES = {"rx": "rx", "ry": "ry", "rz": "rz", "p": "p"}

#         in_flags = self.needs_control          # flags from stages 1 and 2
#         self.needs_control = []                # fresh list for this stage
#         self.optmized = []
#         # no "self.removed = 0" here

#         result: List[Q_Data] = []
#         on_qbits = [[] for _ in range(total_qbits)]

#         for i, gate in enumerate(gates):
#             stack = [on_qbits[q] for q in gate.qbits_index]
#             tops = {s[-1] if s else None for s in stack}
#             prev = next(iter(tops)) if len(tops) == 1 else None

#             if (gate.gate_name in ROTATION_GATES
#                     and prev is not None
#                     and ROTATION_GATES.get(result[prev].gate_name) == gate.gate_name
#                     and result[prev].qbits_index == gate.qbits_index
#                     and len(gate.params) == 1
#                     and len(result[prev].params) == 1):

#                 angle_sum = result[prev].params[0] + gate.params[0]
#                 result[prev] = replace(result[prev], params=[angle_sum])
#                 self.needs_control[prev] = True
#                 self.removed += 1

#                 if math.isclose(math.remainder(angle_sum, 2 * math.pi), 0.0, abs_tol=1e-9):
#                     self.needs_control[prev] = False
#                     logger.info("gate %s on %s sums to %s: no control added",
#                                 gate.gate_name, gate.qbits_index, angle_sum)
#                 continue

#             result.append(gate)
#             self.needs_control.append(in_flags[i])     # was: True
#             for s in stack:
#                 s.append(len(result) - 1)

#         logger.info("total number of gates merged/cancelled %d", self.removed)
#         logger.info("without control: %d of %d", self.needs_control.count(False), len(result))

#         for g, flag in zip(result, self.needs_control):
#             if not flag:
#                 self.optmized.append(g)                # no control
#                 continue
#             control_gate = self.add_control(g)
#             control_gate.qbits_index.insert(0, total_qbits)
#             self.optmized.append(control_gate)

#         return self.optmized


    
#     def _validate(self, gate: Q_Data, total_qbits: int) -> None:
#         if not gate.qbits_index:
#             raise ValueError(f"Gate {gate.gate_name} has no qubits")
#         for q in gate.qbits_index:
#             if not 0 <= q < total_qbits:
#                 raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")
            

#     def add_control(self,q: Q_Data) -> Q_Data:
#             match q.gate_name:
#                 case 'x':   new_name = 'cx'
#                 case 'y':   new_name = 'cy'
#                 case 'z':   new_name = 'cz'
#                 case 'h':   new_name = 'ch'
#                 case 'cx':  new_name = 'ccx'
#                 case 'ccx': new_name = 'mcx'   # Qiskit's C3XGate (3 controls + 1 target)
#                 case _:
#                     # generic fallback: let Qiskit work out the controlled gate
#                     gate_cls = get_standard_gate_name_mapping()[q.gate_name]
#                     gate = gate_cls if not callable(gate_cls) else gate_cls
#                     new_name = gate.control(1).name
#             return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))





    

     