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

| Name (`run_benchmarks.sh`) | Script | Circuit | Default sizes | Interpretation file |
|----------------|--------|---------|---------------|---------------------|
| `cdkm`           | `test_cdkm_benchmark.py`           | CDKM ripple-carry adder | `--qubits 4 6 8` | — |
| `vbe_adder`      | `test_vbe_adder_benchmark.py`      | VBE ripple-carry adder | `--bits 1 2 3` | — |
| `qft_adder`      | `test_qft_adder_benchmark.py`      | Draper QFT adder | `--bits 2 3 4` | — |
| `qft`            | `test_qft_benchmark.py`            | Quantum Fourier transform | `--qubits 4 6 8` | `.txt` |
| `mcx`            | `test_mcx_benchmark.py`            | Multi-controlled X | `--controls 3 4 5` | `.txt` |
| `grover_iterate` | `test_grover_iterate_benchmark.py` | Grover iterate | `--qubits 3 4 5 6 7` | — |
| `heisenberg`     | `test_heisenberg_benchmark.py`     | Heisenberg chain Trotter step | `--qubits 4 6 8` | `.txt` |
| `quantum_volume` | `test_quantum_volume_benchmark.py` | Quantum volume (fixed inputs in `test/qv_inputs/`) | `--qubits 4 6 8` | `.csv` |

Run them:

```bash
./run_benchmarks.sh               # all benchmarks + analysis
./run_benchmarks.sh cdkm mcx      # selected benchmarks only (names from the table)
./run_benchmarks.sh --analysis    # analysis scripts only
./run_benchmarks.sh --print-flags # show the exact command used per benchmark
python run_all.py                 # all benchmarks, no analysis
```

**Reproducibility.** Both runners use the exact flags that produced the committed
CSVs in `results/` (pinned in `report_flags` in `run_benchmarks.sh`; `run_all.py`
reads them from there). Every run uses `--extra-qiskit --repeats 5` plus the size
flag from the table, i.e. 7 methods × 2 optimisation levels (14 equivalence checks
per size). A rerun gives the same rows, CNOT counts, depths and equivalence
results; only `median_build_ms` changes (wall-clock timing). If you change a flag,
change it in `report_flags` and commit the regenerated `results/` with it.

A single script can also be run on its own:

```bash
venv/bin/python test/test_mcx_benchmark.py --extra-qiskit --controls 3 4 5 --repeats 5
```

### Benchmark flags

Every script prints its flags with `--help`.

**Shared by all eight scripts**

| Flag | Default | Meaning |
|------|---------|---------|
| `--repeats N` | `5` | Timed builds per method; the median build time is reported |
| `--extra-qiskit` | off | Also run `Qiskit_optimiser` and `Qiskit_reduction`, giving 7 methods × 2 optimisation levels (0 and 3) = 14 equivalence checks per size. Always on in the runners and in the report CSVs |
| `--csv PATH` | `results/benchmarks/<name>/<name>_benchmark.csv` | Output CSV; any interpretation file is written next to it |

Without `--extra-qiskit` the five methods are `B0` (control every gate),
`Step1` (simplify only), `Step2` (skip only), `Ours` (simplify + skip) and
`Qiskit_control`.

**Size flag per script** (limits keep the full-matrix equivalence check feasible; the default is also the value pinned in the runners)

| Script | Flag | Default | Allowed |
|--------|------|---------|---------|
| `cdkm`           | `--qubits`   | `4 6 8`     | even, 4–10 (qubits = 2·bits + 2) |
| `vbe_adder`      | `--bits`     | `1 2 3`     | 1–3 |
| `qft_adder`      | `--bits`     | `2 3 4`     | 1–4 |
| `qft`            | `--qubits`   | `4 6 8`     | 4, 6, 8 |
| `mcx`            | `--controls` | `3 4 5`     | 3–5 (2k − 1 qubits incl. work qubits) |
| `grover_iterate` | `--qubits`   | `3 4 5 6 7` | 3–7 |
| `heisenberg`     | `--qubits`   | `4 6 8`     | 4, 6, 8 |
| `quantum_volume` | `--qubits`   | `4 6 8`     | 4, 6, 8 (fixed inputs in `test/qv_inputs/`) |

**Script-specific**

| Script | Flag | Default | Meaning |
|--------|------|---------|---------|
| `cdkm` | `--min-gates N` | `0` (pinned) | Repeat the adder until the input has at least N gates |

**Runners**

| Command | Arguments |
|---------|-----------|
| `./run_benchmarks.sh` | none → all benchmarks + analysis; `<name> …` → only those benchmarks; `--analysis` → analysis only; `--print-flags` → print pinned commands |
| `python run_all.py` | none (all benchmarks, same pinned flags) |
| `analysis/*.py` | none |

### Results

All outputs go to `results/`, which is committed so the report figures can be
traced to exact data:

```
results/
├── benchmarks/<name>/
│   ├── <name>_benchmark.csv                  one row per size, method and level
│   └── <name>_benchmark_interpretation.*     written summary (see table)
├── analysis/                                 structure.csv, gate_cost.csv, scaling.csv
└── logs/                                     local run logs (git-ignored)
```

Re-running a benchmark overwrites its CSV in place; use `git diff results/` to
see what changed between runs.

### Analysis

| Script | Output | Purpose |
|--------|--------|---------|
| `analysis/structure_analysis.py` | `results/analysis/structure.csv`, `results/analysis/gate_cost.csv` | Gates removed by simplification, gates left uncontrolled, CNOT cost per gate type |
| `analysis/scaling_timing.py`     | `results/analysis/scaling.csv` | Timing and CNOT count at larger sizes (no equivalence check) |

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
test/                             Benchmark scripts (+ qv_inputs/ fixed QV circuits)
analysis/                         Result analysis scripts
results/                          Benchmark and analysis outputs
instructions.py                   Gate rule tables (inverse map, rotation gates)
setup_env.sh, run.sh              Environment setup / server start
run_benchmarks.sh, run_all.py     Benchmark runners
```
