import json, re, sys, glob, os
from qiskit import QuantumCircuit
from qiskit.circuit import library as L
from qiskit.quantum_info import Operator
OUT = sys.argv[1]
ONE = {'h':L.HGate,'x':L.XGate,'y':L.YGate,'z':L.ZGate,'s':L.SGate,'sdg':L.SdgGate,'t':L.TGate,'tdg':L.TdgGate,
       'cx':L.CXGate,'cy':L.CYGate,'cz':L.CZGate,'ch':L.CHGate,'cs':L.CSGate,'csdg':L.CSdgGate,'ccx':L.CCXGate,'ccz':L.CCZGate,
       'swap':L.SwapGate,'cswap':L.CSwapGate}
PAR = {'p':L.PhaseGate,'rx':L.RXGate,'ry':L.RYGate,'rz':L.RZGate,'cp':L.CPhaseGate,'crx':L.CRXGate,'cry':L.CRYGate,'crz':L.CRZGate}
def add(qc, name, q, p):
    if name in ONE: qc.append(ONE[name](), q)
    elif name in PAR: qc.append(PAR[name](*p), q)
    elif name == 'mcx': qc.append(L.MCXGate(len(q)-1), q)
    else: raise ValueError(name)
for f in sorted(glob.glob('payloads/*.json')):
    n = os.path.basename(f)[:-5]; d = json.load(open(f)); N = d['total_qbits']
    qin = QuantumCircuit(N)
    for g in d['gates']: add(qin, g['gate_name'], g['qbits_index'], g.get('params', []))
    ref = QuantumCircuit(N+1); ref.append(qin.to_gate().control(1), [N]+list(range(N)))
    txt = open(f'{OUT}/{n}.json').read()
    out = [(m[0], json.loads(m[1]), json.loads(m[2])) for m in re.findall(r"gate_name='(\w+)', qbits_index=(\[[^\]]*\]), params=(\[[^\]]*\])", txt)]
    qo = QuantumCircuit(N+1)
    for name, q, p in out: add(qo, name, q, p)
    eq = Operator(ref).equiv(Operator(qo))           # up to global phase
    exact = Operator(ref) == Operator(qo)
    ctrl = sum(1 for o in out if N in o[1])
    print(f"{n:28s} in={len(d['gates']):2d} out={len(out):2d} controlled={ctrl:2d} equiv={eq} exact={exact}")
