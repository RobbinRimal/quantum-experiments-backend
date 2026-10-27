from qiskit import QuantumCircuit
import numpy as np

# 1. Create a quantum circuit with 1 qubit
qc = QuantumCircuit(1)

# 2. Apply an Rx gate with an angle of pi/2 on qubit 0
qc.rx(np.pi / 2, 0)

# 3. Draw the circuit
print(qc.draw())
