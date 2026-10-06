from typing import List
from quantum_api_project.model.Q_gate import Q_Data
from typing import Optional

class Optmize:
    optmized: list[Q_Data]=[]
    result : list[Q_Data]
    # optmized[0]= Q_Data("X",[3])

    def optmize_quantum_gate(self, total_qbits:int, gates:List[Q_Data]):   
        self.optmized: List[Q_Data] = []

        # identity:list[tuple[int, int]]=[]   
        # for i, gate in enumerate(gates):
        #     for j in range(i + 1, len(gates)):
        #        if(gate==gates[j] and j==i+1):
        #             identity.pop
        #             print(f"looking for optmizaton on gate {j} and {gate} ")
        #     identity.append(gate)   

        # print(identity)
        # self.remove_identity(gates,identity)
        result: List[Optional[Q_Data]] = []                
        on_qbits =[[] for _ in range(total_qbits)]
        for i, gate in enumerate(gates):
             gate.gate_name
             gate.qbits_index[0]
             stack=[on_qbits[q] for q in gate.qbits_index]
             
             tops ={s[-1] if s else None for s in stack}
             prev = next(iter(tops)) if len(tops) == 1 else None 
            
             if( 
                  prev is not None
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
        return self.optmized
    

    def remove_identity(self,gates: List[Q_Data],identity: list[tuple[int, int]]):
        
            return None 
         


    def self_inverse_optimization(self,gates :Q_Data):
            
            return None