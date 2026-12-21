"""End-to-end check: README text, payload files and API outputs vs Qiskit control(1)."""
import os, sys, json, re, glob
sys.path.insert(0, os.getcwd())
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quantum_api_project.settings")
import django; django.setup()
from django.conf import settings; settings.ALLOWED_HOSTS = ['*']
from django.test import Client
from qiskit import QuantumCircuit
from qiskit.quantum_info import Operator
from quantum_api_project.logic import compose_circuit as cc
from quantum_api_project.model.Q_gate import Q_Data

comp = cc.Quantum_Circuit_Composer()
def circ(n, gates): return comp.build_circuit(n, [Q_Data(gate_name=g[0], qbits_index=list(g[1]), params=list(g[2])) for g in gates])
def ref_ctrl(N, gates):
    qin = circ(N, [(g["gate_name"], g["qbits_index"], g.get("params", [])) for g in gates])
    r = QuantumCircuit(N + 1); r.append(qin.to_gate().control(1), [N] + list(range(N))); return r
def parse_list(s):  # "cx[3,1] crx[3,2]" -> gates (no params)
    return [(m[0], [int(x) for x in m[1].split(',')]) for m in re.findall(r'(\w+)\[([\d,]+)\]', s)]

readme = open('README.md').read()
c = Client(); ok = True

# 1) circuit payloads through /api/optmize (+ image + draw)
for f in sorted(glob.glob('payloads/*.json')):
    n = os.path.basename(f)[:-5]; d = json.load(open(f)); N = d['total_qbits']
    codes = [c.post(u, data=json.dumps(d), content_type='application/json').status_code
             for u in ('/api/draw-circuit/', '/api/optmize/image')]
    txt = c.post('/api/optmize', data=json.dumps(d), content_type='application/json').content.decode()
    out = [(m[0], json.loads(m[1]), json.loads(m[2])) for m in re.findall(r"gate_name='(\w+)', qbits_index=(\[[^\]]*\]), params=(\[[^\]]*\])", txt)]
    exact = Operator(ref_ctrl(N, d['gates'])) == Operator(circ(N + 1, out))
    # README expected-output line (only check gate names/wires when it is an explicit list)
    blk = readme.split(f'<code>{f}</code>')[1].split('</details>')[0]
    exp = re.search(r'\*\*Expected output:\*\* (.*)', blk).group(1)
    rd = 'n/a (summary)'
    if re.fullmatch(r'(`\w+\[[\d,]+\]` ?)+|`[^`]*`', exp.strip()) and '×' not in exp and 'every' not in exp:
        rd = parse_list(exp) == [(o[0], o[1]) for o in out]
    ctrl = sum(N in o[1] for o in out)
    okk = exact and codes == [200, 200] and rd is not False
    ok &= okk
    print(f"{n:26s} http={codes} out={len(out):2d} ctrl={ctrl:2d} exact={exact} readme_list={rd}")

# 2) compose payload through /api/compose, capture circuit before drawing
captured = {}
orig = cc.Quantum_Circuit_Composer.draw
def spy(self, qc, measure=True): captured['qc'] = qc.copy(); return orig(self, qc, measure)
cc.Quantum_Circuit_Composer.draw = spy
for f in sorted(glob.glob('payloads/compose/*.json')):
    body = json.load(open(f)); W = body['total_qbits']
    r = c.post('/api/compose', data=json.dumps(body), content_type='application/json')
    ref = QuantumCircuit(W)
    for p in body['parts']:
        ref.compose(ref_ctrl(p['total_qbits'], p['gates']), qubits=p['qubit_map'], inplace=True)
    got = captured['qc']
    api_exact = Operator(ref) == Operator(got)
    # README composed-output lists (global wires)
    sec = readme.split('**Composed output**')[1].split('![')[0]
    lists = re.findall(r'control wire \d+\): `([^`]*)`', sec)
    rgates = [g for l in lists for g in parse_list(l)]
    api_gates = [(i.operation.name, [got.find_bit(q).index for q in i.qubits]) for i in got.data]
    # params come from the API circuit; README lists only names+wires
    readme_circ = QuantumCircuit(W)
    for (nm, q), inst in zip(rgates, got.data): readme_circ.append(inst.operation, q)
    readme_match = [(n, q) for n, q in rgates] == [(n if n != 'mcx' else n, q) for n, q in [(g[0], g[1]) for g in api_gates]] or None
    names_ok = [q for _, q in rgates] == [q for _, q in api_gates]
    readme_exact = Operator(ref) == Operator(readme_circ)
    png = r['Content-Type'] == 'image/png' and r.content[:4] == b'\x89PNG'
    ok &= api_exact and names_ok and readme_exact and r.status_code == 200
    print(f"{os.path.basename(f):26s} http={r.status_code} png={png} gates={got.size()} api_exact={api_exact} readme_wires_match={names_ok} readme_circuit_exact={readme_exact}")
    print("   api gate names:", [g[0] for g in api_gates])
print("ALL VERIFIED" if ok else "FAILURES ABOVE")
