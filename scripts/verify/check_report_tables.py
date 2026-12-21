import csv, re
R = open('/Users/bjungbogati/Downloads/Quantum_project_final (1)/Quantum_project_final.md').read()
FAM = {'CDKM adder':'cdkm','VBE adder':'vbe_adder','QFT adder':'qft_adder','QFT':'qft','MCX V-chain':'mcx',
       'Grover iterate':'grover_iterate','Heisenberg chain':'heisenberg','Quantum volume':'quantum_volume'}
D = {}
for f in FAM.values():
    for r in csv.DictReader(open(f'results/benchmarks/{f}/{f}_benchmark.csv')):
        D[(f, int(r['input_qubits']), r['method'], int(r['optimisation_level']))] = r
def v(f,n,m,l,c='cnot_count'): return D[(f,n,m,l)][c]
def cnot(f,n,m,l): return int(v(f,n,m,l))
def sizes(f): return sorted({k[1] for k in D if k[0]==f})
SK={'cdkm':'cdkm','vbe_adder':'vbe','qft_adder':'qftadd','qft':'qft','mcx':'mcx','grover_iterate':'grover','heisenberg':'heis','quantum_volume':'qv'}
QK = ['Qiskit_control','Qiskit_optimiser','Qiskit_reduction']
bad = []; checked = 0; PER={}
def chk(tab, key, rep, got, tol=0.051):
    global checked; checked += 1; PER[tab]=PER.get(tab,0)+1
    try: ok = abs(float(rep) - float(got)) <= tol
    except: ok = str(rep) == str(got)
    if not ok: bad.append(f'{tab} {key}: report={rep} backend={got}')
def pct(a,b): return round(100*(1-a/b),1)
def table(n):   # rows of a report table: lines starting with | after '**Table n:**'
    s = R.split(f'**Table {n}:**')[1]; rows=[]
    for l in s.split('\n')[1:]:
        if l.startswith('|'): rows.append([c.strip() for c in l.strip('|').split('|')])
        elif rows and (not l.strip() or l.strip()=='(%) (%)'): continue
        elif rows: break
    return rows
def num(x): return x.replace('−','-').replace('%','').replace('×','').replace('*','').strip()
def famrows(n, ncols):
    out=[]; cur=None
    for r in table(n):
        if r[0] in FAM: cur=FAM[r[0]]
        if r[0].startswith('all') or r[0].startswith('All'): cur_tot=True
        if cur and len(r)>1 and r[1].isdigit() and int(r[1]) in sizes(cur): out.append((cur,int(r[1]),[num(x) for x in r[2:]]))
    return out

# 6.4 / 6.5 CDKM level 3 cnot, depth
for tab,col in (('6.4','cnot_count'),('6.5','depth')):
    for r in table(tab):
        if not r[0].isdigit(): continue
        n=int(r[0]); b0,ours,qc=(int(v('cdkm',n,m,3,col)) for m in ('B0','Ours','Qiskit_control'))
        for rep,got in zip([num(x) for x in r[1:6]],[b0,ours,qc,pct(ours,b0),pct(ours,qc)]): chk(tab,(n,),rep,got)
# 6.6 CDKM time
for r in [r for r in table('6.6') if r[0].isdigit()]:
    n=int(r[0]); chk('6.6',(n,'ours ms'),r[1],float(v('cdkm',n,'Ours',0,'median_build_ms')),0.006); chk('6.6',(n,'qiskit ms'),r[2],float(v('cdkm',n,'Qiskit_control',0,'median_build_ms')),0.006)
# 6.7 / 6.8 CDKM L0
for r in table('6.7'):
    if r[0].isdigit():
        n=int(r[0]); [chk('6.7',(n,m),num(x),cnot('cdkm',n,m,0)) for x,m in zip(r[1:],['B0','Step1','Step2','Ours'])]
# 6.9 CDKM L3 all options
for r in table('6.9'):
    if r[0].isdigit():
        n=int(r[0]); [chk('6.9',(n,m),num(x),cnot('cdkm',n,m,3)) for x,m in zip(r[1:],['B0','Ours']+QK)]
# 6.12 L3 others
for f,n,c in famrows('6.12',0):
    b0,ours,qc=cnot(f,n,'B0',3),cnot(f,n,'Ours',3),cnot(f,n,'Qiskit_control',3); best=min(cnot(f,n,m,3) for m in QK)
    for rep,got in zip(c,[b0,ours,qc,best,pct(ours,b0),pct(ours,best)]): chk('6.12',(f,n),rep,got)
# 6.13 depth L3, savings, times, equivalence
for f,n,c in famrows('6.13',0):
    c=[x for x in c if x!='']
    b0,ours,qc=(int(v(f,n,m,3,'depth')) for m in ('B0','Ours','Qiskit_control'))
    eq=sum(D[(f,n,m,l)]['equivalent']=='True' for m in ['B0','Step1','Step2','Ours']+QK for l in (0,3))
    exp=[b0,ours,pct(ours,b0),pct(ours,qc),float(v(f,n,'Ours',0,'median_build_ms')),float(v(f,n,'Qiskit_control',0,'median_build_ms')),f'{eq}/14']
    for i,(rep,got) in enumerate(zip(c,exp)): chk('6.13',(f,n,i),rep,got,0.006 if i in (4,5) else 0.051)
# 6.14 L0 per size + family totals
tot={}
for f,n,c in famrows('6.14',0):
    g=[cnot(f,n,m,0) for m in ('B0','Step1','Step2','Ours')]
    b0,s1,s2,o=g; exp=g+[pct(s1,b0), round(100*(s1-o)/b0,1), pct(o,b0)]
    for rep,got in zip(c,exp): chk('6.14',(f,n),rep,got)
for f in FAM.values():
    t=[sum(cnot(f,n,m,0) for n in sizes(f)) for m in ('B0','Step1','Step2','Ours')]; tot[f]=t
allt=[sum(t[i] for t in tot.values()) for i in range(4)]
rows=table('6.14'); cur=None; fams=[]
for r in rows:
    if r[0] in FAM: cur=FAM[r[0]]
    if r[0]=='all sizes': fams.append((cur,r))
    if r[0]=='All circuits': fams.append(('ALL',r))
for f,r in fams:
    t=allt if f=='ALL' else tot[f]; b0,s1,s2,o=t
    vals=[num(x) for x in r[1:] if x!='']
    for rep,got in zip(vals,t+[pct(s1,b0),round(100*(s1-o)/b0,1),pct(o,b0)]): chk('6.14 total',f,rep,got)
# 6.16 L3 sums per family
for r in table('6.16'):
    if r[0] in FAM:
        f=FAM[r[0]]; sm=lambda m: sum(cnot(f,n,m,3) for n in sizes(f))
        for rep,m in zip(r[1:6],['B0','Ours']+QK): chk('6.16',(f,m),num(rep),sm(m))
        w=t_=l=0
        for n in sizes(f):
            o=cnot(f,n,'Ours',3); b=min(cnot(f,n,m,3) for m in QK); w+=o<b; t_+=o==b; l+=o>b
        chk('6.16',(f,'W/T/L'),r[6],f'{w}/{t_}/{l}')
# 6.15 totals in caption / text
L0=sum(cnot(f,n,'B0',0) for f in FAM.values() for n in sizes(f)); L3=sum(cnot(f,n,'B0',3) for f in FAM.values() for n in sizes(f))
O3=sum(cnot(f,n,'Ours',3) for f in FAM.values() for n in sizes(f)); BQ=sum(min(cnot(f,n,m,3) for m in QK) for f in FAM.values() for n in sizes(f))
chk('6.15 caption','B0 L0',10150,L0); chk('6.15 caption','B0 L3',8547,L3); chk('text','Ours L3 total',4316,O3); chk('text','best Qiskit total',7033,BQ)
chk('text','% fewer vs best Qiskit',38.6,pct(O3,BQ))
# 6.18 level0 / level3 family savings
for r in table('6.18'):
    if r[0] in FAM:
        f=FAM[r[0]]; s=lambda m,l: sum(cnot(f,n,m,l) for n in sizes(f))
        chk('6.18',(f,'L0'),num(r[1]),pct(s('Ours',0),s('B0',0))); chk('6.18',(f,'L3'),num(r[3]),pct(s('Ours',3),s('B0',3)))
        st=[float(x['uncontrolled_percent']) for x in csv.DictReader(open('results/analysis/structure.csv')) if x['key']==SK[f]]
        rng=f'{min(st):.1f}–{max(st):.1f} %' if min(st)!=max(st) else f'{min(st):.1f} %'
        chk('6.18',(f,'uncontrolled range'),r[2],rng)
# 6.19
for r in table('6.19'):
    if r[0] in FAM:
        f=FAM[r[0]]; a,b=sizes(f)[0],sizes(f)[-1]
        exp=[f'{a}–{b}',pct(cnot(f,a,'Ours',0),cnot(f,a,'B0',0)),pct(cnot(f,b,'Ours',0),cnot(f,b,'B0',0)),float(v(f,a,'Ours',0,'median_build_ms')),float(v(f,b,'Ours',0,'median_build_ms'))]
        for i,(rep,got) in enumerate(zip([num(x) for x in r[1:]],exp)): chk('6.19',(f,i),rep,got,0.006 if i>2 else 0.051)
# 6.20 scaling
S={(x['key'],int(x['input_qubits'])):x for x in csv.DictReader(open('results/analysis/scaling.csv'))}
for r in table('6.20'):
    if r[0] in FAM:
        x=S[(SK[FAM[r[0]]],int(r[1]))]
        for rep,c in zip(r[2:],['input_gates','control_all_cnot','ours_cnot','saving_percent','control_all_ms','ours_ms']): chk('6.20',(r[0],r[1],c),num(rep),float(x[c]),0.051)
# 6.17 gate cost
G={x['gate']:x for x in csv.DictReader(open('results/analysis/gate_cost.csv'))}
print('gate_cost.csv:',{k:(x['cnot_plain'],x['cnot_controlled']) for k,x in G.items()})
print(PER); print(f'checked {checked} values, mismatches {len(bad)}'); print('\n'.join(bad))
