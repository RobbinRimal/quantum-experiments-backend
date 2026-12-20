# Quantum Experiments Backend

A Django REST API for building, drawing and optimising quantum circuits with Qiskit,
plus a benchmark suite that measures how well the optimiser reduces the cost of
**adding a control qubit** to a circuit.

The optimiser (`Optmize`) takes a gate list and returns a controlled version of it.
Instead of controlling every gate, it:

1. **Simplifies** the gate list — cancels self-inverse pairs (`h h`, `cx cx`, …),
   partner pairs (`t tdg`, `s sdg`) and merges consecutive rotations.
2. **Skips** gates that do not need a control — it finds compute / uncompute blocks
   (`U · V · U†`) and controls only the middle part `V`.

The control qubit is added on wire index `total_qbits`.

## Requirements

- Python 3.14
- Qiskit 2.5, Django 6.1, Django REST Framework 3.18 (see `requirements.txt`)

## Setup

```bash
git clone https://github.com/RobbinRimal/quantum-experiments-backend.git
cd quantum-experiments-backend
./setup_env.sh            # creates venv/, installs deps, migrates, starts the server
```

Use `./setup_env.sh --rebuild` to recreate the virtual environment.
Manual alternative:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python manage.py migrate
./run.sh                  # venv/bin/python manage.py runserver
```

The server runs at `http://127.0.0.1:8000/`.

## API

| Method | Endpoint              | Returns | Description |
|--------|-----------------------|---------|-------------|
| GET    | `/api/run-circuit/`   | PNG     | Draws a fixed demo circuit |
| POST   | `/api/draw-circuit/`  | PNG     | Draws the posted circuit |
| POST   | `/api/optmize`        | text    | Optimised, controlled gate list |
| POST   | `/api/optmize/image`  | PNG     | Optimised, controlled circuit as image |
| POST   | `/api/compose`        | PNG     | Combines several (optionally optimised) parts into one circuit |

### Circuit payload

Used by `/api/draw-circuit/`, `/api/optmize` and `/api/optmize/image`:

```json
{
  "total_qbits": 3,
  "gates": [
    { "gate_name": "h",  "qbits_index": [0] },
    { "gate_name": "cx", "qbits_index": [0, 1] },
    { "gate_name": "rz", "qbits_index": [2], "params": [1.5708] }
  ]
}
```

### Compose payload

```json
{
  "optimize": true,
  "total_qbits": 8,
  "parts": [
    { "total_qbits": 3, "gates": [ ... ], "qubit_map": [0, 1, 2, 3] },
    { "total_qbits": 2, "gates": [ ... ] }
  ]
}
```

- `optimize` (default `true`) — each part is optimised, which adds one control wire,
  so `qubit_map` needs `total_qbits + 1` entries.
- `qubit_map` (optional) — wires the part is placed on; if omitted, the part goes on
  the next free wires.
- `total_qbits` (optional) — total width of the result.

Example:

```bash
curl -X POST http://127.0.0.1:8000/api/optmize/image \
  -H "Content-Type: application/json" \
  -d '{"total_qbits":2,"gates":[{"gate_name":"h","qbits_index":[0]},{"gate_name":"cx","qbits_index":[0,1]},{"gate_name":"h","qbits_index":[0]}]}' \
  --output circuit.png
```

## Benchmarks

Eight benchmark circuits are in `test/`. Each script builds the circuit at several
sizes, adds a control with every method (project optimiser, gate-by-gate control,
Qiskit built-ins), transpiles at two optimisation levels, checks numerical
equivalence (including global phase) and records CNOT count, depth and time.

| Script | Circuit |
|--------|---------|
| `test_cdkm_benchmark.py`           | CDKM ripple-carry adder |
| `test_vbe_adder_benchmark.py`      | VBE ripple-carry adder |
| `test_qft_adder_benchmark.py`      | QFT-based adder |
| `test_qft_benchmark.py`            | Quantum Fourier transform |
| `test_mcx_benchmark.py`            | Multi-controlled X |
| `test_grover_iterate_benchmark.py` | Grover iterate |
| `test_heisenberg_benchmark.py`     | Heisenberg model time evolution |
| `test_quantum_volume_benchmark.py` | Quantum volume (fixed inputs in `test/qv_inputs/`) |

Run them:

```bash
./run_benchmarks.sh               # all benchmarks + analysis
./run_benchmarks.sh cdkm mcx      # selected benchmarks only
./run_benchmarks.sh --analysis    # analysis scripts only
python run_all.py                 # all benchmarks, no analysis
```

Results are written to `<name>_benchmark.csv` in the project root, with
interpretation files (`*_interpretation.txt` / `.csv`) for some circuits.

### Analysis

| Script | Output | Purpose |
|--------|--------|---------|
| `analysis/structure_analysis.py` | `structure.csv`, `gate_cost.csv` | Gates removed by simplification, gates left uncontrolled, CNOT cost per gate type |
| `analysis/scaling_timing.py`     | `scaling.csv` | Timing and CNOT count at larger sizes (no equivalence check) |

## Project structure

```
quantum_api_project/
├── controller/view.py            API endpoints
├── logic/
│   ├── logic_optmize.py          Optimiser (simplify + skip uncontrolled gates)
│   ├── compose_circuit.py        Builds, composes and draws circuits
│   ├── draw_Quantumcircuit.py    Draws a gate list as PNG
│   └── Quantum_logic.py          Qiskit circuit → gate objects
├── model/
│   ├── Q_gate.py                 Q_Data gate model
│   └── Q_Data_Serializer.py      Request serializers
├── settings.py, urls.py
test/                             Benchmark scripts
analysis/                         Result analysis scripts
instructions.py                   Gate rule tables (inverse map, rotation gates)
setup_env.sh, run.sh              Environment setup / server start
run_benchmarks.sh, run_all.py     Benchmark runners
```
