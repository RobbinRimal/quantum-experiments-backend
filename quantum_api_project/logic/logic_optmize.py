import logging
import math
from dataclasses import replace
from typing import Callable, List, Optional, Union

from qiskit.circuit.library import get_standard_gate_name_mapping
from quantum_api_project.model.Q_gate import Q_Data

logger = logging.getLogger(__name__)

CANCEL = object()   # sentinel: "remove both gates"
Rule = Callable[[Q_Data, Q_Data], Union[None, Q_Data, object]]

SELF_INVERSE = {"h", "x", "y", "z", "cx", "ccx"}
PARTNERS = {"t": "tdg", "tdg": "t", "s": "sdg", "sdg": "s"}
# a full turn is the identity for p, but only 4π is for rx/ry/rz (2π gives -I,
# which turns into a real phase once the gate is controlled)
ROTATION_PERIOD = {"p": 2 * math.pi, "rx": 4 * math.pi, "ry": 4 * math.pi, "rz": 4 * math.pi}


# ---------- rules: each one only looks at two adjacent gates ----------
# return CANCEL (drop both), a Q_Data (replace prev with it), or None (no change)

# module level: gates with an exact inverse
SELF_INVERSE_ALL = {"h", "x", "y", "z", "cx", "cy", "cz", "ch", "ccx", "swap"}

def _inverse(gate: Q_Data) -> Optional[Q_Data]:
    name = gate.gate_name
    if name in SELF_INVERSE_ALL:
        return gate
    if name in PARTNERS:                                   # t<->tdg, s<->sdg
        return replace(gate, gate_name=PARTNERS[name])
    if name in ROTATION_PERIOD and len(gate.params) == 1:  # rx, ry, rz, p
        return replace(gate, params=[-gate.params[0]])
    return None                                            # unknown: never treated as compute/uncompute

def _is_inverse(a: Q_Data, b: Q_Data) -> bool:
    inv = _inverse(a)
    return (inv is not None
            and inv.gate_name == b.gate_name
            and inv.qbits_index == b.qbits_index
            and len(inv.params) == len(b.params)
            and all(math.isclose(x, y, abs_tol=1e-9) for x, y in zip(inv.params, b.params)))

def self_inverse_rule(prev: Q_Data, gate: Q_Data):
    if (gate.gate_name in SELF_INVERSE
            and prev.gate_name == gate.gate_name
            and prev.qbits_index == gate.qbits_index):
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

    def __init__(self):
        self.removed = 0

    # ---------- the only public entry point ----------
    def optmize_quantum_gate(self, total_qbits: int, gates: List[Q_Data]) -> List[Q_Data]:
        self.removed = 0
        for g in gates:
            self._validate(g, total_qbits)

        current = list(gates)
        for rule in self._RULES:
            current = self._apply_rule(current, total_qbits, rule)

        logger.info("total number of gates merged/cancelled %d", self.removed)
        skip = self._find_uncontrolled(current)
        return [g if i in skip else self._controlled(g, total_qbits)
                for i, g in enumerate(current)]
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
                case _:
                    # generic fallback: let Qiskit work out the controlled gate
                    gate_cls = get_standard_gate_name_mapping()[q.gate_name]
                    gate = gate_cls if not callable(gate_cls) else gate_cls
                    new_name = gate.control(1).name
            return Q_Data(gate_name=new_name, qbits_index=list(q.qbits_index), params=list(q.params))

    def _find_uncontrolled(self, gates: List[Q_Data], max_action_len: int = 3) -> set:
        """Indices of gates that belong to a compute / uncompute block and need no control."""
        n = len(gates)
        candidates = []                       # (depth k, action start a, action end b)

        for a in range(1, n):
            for length in range(1, max_action_len + 1):
                b = a + length                # action = gates[a:b]
                if b >= n:
                    break
                k = 0                         # how far the mirror goes outward
                while (a - 1 - k >= 0 and b + k < n
                       and _is_inverse(gates[a - 1 - k], gates[b + k])):
                    k += 1
                if k:
                    candidates.append((k, a, b))

        # biggest blocks first, and blocks must not overlap
        candidates.sort(key=lambda c: (-c[0], c[1]))
        taken = [False] * n
        uncontrolled = set()
        for k, a, b in candidates:
            lo, hi = a - k, b + k             # whole block = gates[lo:hi]
            if any(taken[lo:hi]):
                continue
            taken[lo:hi] = [True] * (hi - lo)
            uncontrolled.update(range(lo, a))   # compute
            uncontrolled.update(range(b, hi))   # uncompute
            logger.info("compute/uncompute block %d..%d: only gates %d..%d are controlled",
                        lo, hi - 1, a, b - 1)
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





    

     