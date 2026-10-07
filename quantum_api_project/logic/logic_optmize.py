from typing import List
from quantum_api_project.model.Q_gate import Q_Data
from typing import Optional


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
    optmized: list[Q_Data]=[]
    # result : list[Q_Data]

    def optmize_quantum_gate(self, total_qbits:int, gates:List[Q_Data]):   
        self.optmized: List[Q_Data] = []

        result: List[Optional[Q_Data]] = []                
        on_qbits =[[] for _ in range(total_qbits)]
        for i, gate in enumerate(gates):
             gate.gate_name
             gate.qbits_index[0]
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
             else:
                result.append(gate)
                for s in stack:
                    s.append(len(result)-1)

        self.optmized= [g for g in result if g is not None]
        return self.matching_Partner_Pairs(self.optmized,total_qbits)
         
    

    def matching_Partner_Pairs(self,gates:List([Q_Data]),total_qbits:int):
          print(f"the data i am desperate to look at {gates}")
          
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
             else:
                result.append(gate)
                for s in stack:
                    s.append(len(result)-1)

          self.optmized= [g for g in result if g is not None]
          return self.optmized 




    

     