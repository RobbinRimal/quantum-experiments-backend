
from qiskit import QuantumCircuit
from quantum_api_project.model.Q_gate import Q_Data



class quantum_logic:
    circuit_data:list[Q_Data]=[]
    # q_index : list[int]=[]
    @classmethod
    def convert_quntum_circuit_into_object(cls,quantumCircuit:QuantumCircuit):
            cls.circuit_data=[]
            for  instruction in quantumCircuit.data:
                
                
                gatename=instruction.operation.name 
                q_index:list[int]=[]
                for qbit_index in instruction.qubits :
                   

                    qbit_index = quantumCircuit.find_bit(qbit_index).index
                    # print(qbit_index)
                    q_index.append(qbit_index)
                    
                    # print(qbit_index.index)
            
                cls.circuit_data.append(Q_gate.UserData(gatename,q_index))
        
            return  cls.circuit_data