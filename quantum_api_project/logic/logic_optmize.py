from typing import List
from quantum_api_project.model.Q_gate import Q_Data
from typing import Optional
import math
from dataclasses import replace


# INVERSE_MAP = {
#     # Self-Inverse Gates (G * G = I)
#     "h": "h",
#     "x": "x",
#     "y": "y",
#     "z": "z",
#     "cx": "cx",
#     "ccx": "ccx",
# }

##This method will cancel the Self inverse gate

class Optmize:
    _THE_INVERSE_LIST=["h","x", "y","z","cx","ccx"]
    # optmized: list[Q_Data]=[]
    # # result : list[Q_Data]
    # removed =0
    def __init__(self):
        self.optmized: List[Q_Data] = []
        self.removed = 0

    def optmize_quantum_gate(self, total_qbits:int, gates:List[Q_Data]):   
        self.removed = 0
        self.optmized: List[Q_Data] = []

        result: List[Optional[Q_Data]] = []                
        on_qbits =[[] for _ in range(total_qbits)]
        for i, gate in enumerate(gates):
             self._validate(gate, total_qbits)  
             stack=[on_qbits[q] for q in gate.qbits_index]
             
             
             tops ={s[-1] if s else None for s in stack}
             prev = next(iter(tops)) if len(tops) == 1 else None 
            
             if(  gate.gate_name in self._THE_INVERSE_LIST
                  and prev is not None
                  and result[prev].gate_name==gate.gate_name
                  and result[prev].qbits_index==gate.qbits_index

             ):
                     result [prev]=None
                     for s in stack:
                        s.pop()
                     self.removed += 2
             else:
                result.append(gate)
                for s in stack:
                    s.append(len(result)-1)

        self.optmized= [g for g in result if g is not None]
        # return self.optmized
        return self.matching_Partner_Pairs(self.optmized,total_qbits)
         
    

    def matching_Partner_Pairs(self,gates:List[Q_Data],total_qbits:int):          
          pairs_map={
                "t": "tdg",
                "tdg": "t",
                "s": "sdg",
                "sdg": "s"
          }


          self.optmized: List[Q_Data] = []

          result: List[Optional[Q_Data]] = []                
          on_qbits =[[] for _ in range(total_qbits)]
          for i, gate in enumerate(gates):
             gate.gate_name
             gate.qbits_index[0]
             stack=[on_qbits[q] for q in gate.qbits_index]
             
             tops ={s[-1] if s else None for s in stack}
             prev = next(iter(tops)) if len(tops) == 1 else None 
            
             if(  gate.gate_name in pairs_map
                  and prev is not None
                  and pairs_map.get(result[prev].gate_name)==gate.gate_name
                  and result[prev].qbits_index==gate.qbits_index

             ):
                     result [prev]=None
                     for s in stack:
                        s.pop()
                     self.removed += 2
             else:
                result.append(gate)
                for s in stack:
                    s.append(len(result)-1)
          self.optmized= [g for g in result if g is not None]
        #   return self.optmized 
          return self.optmizing_rotational_gates(self.optmized,total_qbits)
    
    def optmizing_rotational_gates(self,gates:List[Q_Data],total_qbits:int):          
          ROTATION_GATES = {"rx":"rx", 
                            "ry":"ry", 
                            "rz":"rz", 
                            "p":"p"}



          self.optmized: List[Q_Data] = []

          result: List[Optional[Q_Data]] = []                
          on_qbits =[[] for _ in range(total_qbits)]
          for i, gate in enumerate(gates):
             gate.gate_name
             gate.qbits_index[0]
             stack=[on_qbits[q] for q in gate.qbits_index]
             
             tops ={s[-1] if s else None for s in stack}
             prev = next(iter(tops)) if len(tops) == 1 else None 
            
             if(  gate.gate_name in ROTATION_GATES
                  and prev is not None
                  and ROTATION_GATES.get(result[prev].gate_name)==gate.gate_name
                  and result[prev].qbits_index==gate.qbits_index
                  and len(gate.params)==1
                  and len(result[prev].params)==1


             ):
                     angle_sum =result[prev].params[0]+gate.params[0]
                    
                     if math.isclose(math.remainder(angle_sum,2*math.pi),0.0, abs_tol=1e-9):
                        result [prev]=None
                        for s in stack:
                            s.pop()
                        self.removed += 2
                     else:
                        result[prev]=replace(result[prev], params=[angle_sum])
                        self.removed+=1
                     continue
             result.append(gate)
             for s in stack:
                   s.append(len(result)-1)
          print(f"total number of gate removed {self.removed}")
          self.optmized= [g for g in result if g is not None]
          return self.optmized 


    
    def _validate(self, gate: Q_Data, total_qbits: int) -> None:
        if not gate.qbits_index:
            raise ValueError(f"Gate {gate.gate_name} has no qubits")
        for q in gate.qbits_index:
            if not 0 <= q < total_qbits:
                raise ValueError(f"Qubit {q} out of range (0..{total_qbits - 1})")




    

     