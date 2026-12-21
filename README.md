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

## How it works: examples

Each pair shows a circuit before and after `/api/optmize/image`. The control is
the new last wire. Gates in a compute block `U` and its uncompute `U†` stay
uncontrolled. Only the action in between gets the control.

<table>
<tr><th>Pattern</th><th>Input</th><th>Optimised and controlled</th></tr>
<tr>
<td><b>Compute–action–uncompute</b><br>U = <code>x h s t</code>, action = two <code>cx</code>, then U†. Only the two <code>cx</code> are controlled (they become <code>ccx</code> on wire 4).</td>
<td><img src="docs/images/example_compute_action_uncompute.png" width="300"></td>
<td><img src="docs/images/example_compute_action_uncompute_result.png" width="340"></td>
</tr>
<tr>
<td><b>Reordered inverse</b><br><code>s z · h · sdg z</code>: the uncompute is in a different order, but <code>s</code> and <code>z</code> commute, so it is still U†. Only <code>h</code> is controlled.</td>
<td><img src="docs/images/example_reordered_inverse.png" width="280"></td>
<td><img src="docs/images/example_reordered_inverse_result.png" width="300"></td>
</tr>
<tr>
<td><b>Block detection</b><br><code>s · z t h x · sdg</code>: <code>s … sdg</code> is the block. The four gates in between are controlled (<code>t</code> becomes <code>cp(π/4)</code>).</td>
<td><img src="docs/images/example_block_detection.png" width="300"></td>
<td><img src="docs/images/example_block_detection_result.png" width="340"></td>
</tr>
<tr>
<td><b>Nested blocks</b><br>An inner block (<code>cx h … h cx</code>) inside an outer one (<code>h … h</code>). Only the three action gates are controlled.</td>
<td><img src="docs/images/example_nested_blocks.png" width="340"></td>
<td><img src="docs/images/example_nested_blocks_result.png" width="360"></td>
</tr>
</table>

**Why rotations and phases merge differently.** The simplify step removes a run of
phase gates (`p`) whose angles sum to a multiple of 2π, but a run of
`rx`/`ry`/`rz` only when the sum is a multiple of 4π (`ROTATION_PERIOD` in
`logic_optmize.py`). `P(2π) = I`, while `Rx(2π) = −I`: a global phase that
becomes a *relative* phase once the gate is controlled, so it cannot be dropped.

<img src="docs/images/phase_vs_rotation_periodicity.png" width="560" alt="Diagonal entry of P(θ) and Rx(θ): P returns to I at 2π, Rx only at 4π">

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

Two example circuits, before and after the optimiser (control on the last wire).
The CDKM one is the benchmark input at 3 bits; the Grover one is a textbook
variant, not the exact benchmark input (see its note):

<table>
<tr><th>Circuit</th><th>Input</th><th>Optimised and controlled</th></tr>
<tr>
<td><b>CDKM adder</b>, 3 bits (8 qubits, 19 gates). Only 7 gates get the control; the compute–uncompute pairs of the ripple-carry ladder stay uncontrolled. At level 3 this is 84 CNOTs instead of 162 for Control-all (<code>results/benchmarks/cdkm/</code>).</td>
<td><img src="docs/images/benchmark_cdkm_8q.png" width="420"></td>
<td><img src="docs/images/benchmark_cdkm_8q_result.png" width="420"></td>
</tr>
<tr>
<td><b>Grover iteration</b>, 3 qubits, textbook form: an initial <code>h</code> layer, oracle marking <code>111</code>, then the diffuser (21 gates). Two <code>h h</code> pairs on wire 2 cancel (21 → 17 gates), the <code>h</code>/<code>x</code> layers around the Toffolis form compute–uncompute blocks, and only 5 of the 17 gates get the control. The benchmark's own 3-qubit input (<code>test_grover_iterate_benchmark.py</code>) differs: no initial <code>h</code> layer, marked state <code>101</code>, 20 gates, of which 18 remain and 4 get the control.</td>
<td><img src="docs/images/benchmark_grover_3q.png" width="420"></td>
<td><img src="docs/images/benchmark_grover_3q_result.png" width="420"></td>
</tr>
</table>

Run them:

```bash
./run_benchmarks.sh               # all benchmarks + analysis
./run_benchmarks.sh cdkm mcx      # selected benchmarks only (names from the table)
./run_benchmarks.sh --analysis    # analysis scripts only
./run_benchmarks.sh --print-flags # show the exact command used per benchmark
./run_benchmarks.sh --help        # usage and benchmark names
venv/bin/python run_all.py        # all benchmarks, no analysis
```

**Reproducibility.** Both runners use the exact flags that produced the committed
CSVs in `results/` (pinned in `report_flags` in `run_benchmarks.sh`; `run_all.py`
reads them from there). Every run uses `--extra-qiskit --repeats 5` plus the size
flag from the table, i.e. 7 methods × 2 optimisation levels (14 equivalence checks
per size). A rerun gives the same rows, CNOT counts, depths and equivalence
results; only `median_build_ms` changes (wall-clock timing). If you change a flag,
change it in `report_flags` and commit the regenerated `results/` with it.

**Run time.** A full `./run_benchmarks.sh` takes about 15 minutes on a laptop
(Python 3.14, Qiskit 2.5.2). Most of it is `vbe_adder` (about 8 minutes): at 3 bits
the controlled circuit has 11 qubits, and each of its 14 equivalence checks builds
the full 2048 × 2048 unitary. The other benchmarks take under about a minute each,
the analysis scripts about 20 seconds. Progress is printed as it runs, also when
the output is piped, e.g.
`mkdir -p results/logs && ./run_benchmarks.sh | tee results/logs/run.log`.

A single script can also be run on its own:

```bash
venv/bin/python test/test_mcx_benchmark.py --extra-qiskit --controls 3 4 5 --repeats 5
```

### Live benchmark payloads

For live benchmark testing against the running API, `payloads/` holds eight small circuits, one JSON file each, ready to post to `/api/optmize`, `/api/optmize/image` or `/api/draw-circuit/`. Each one tests one feature of the optimiser (step 1: cancel and merge; step 2: compute–action–uncompute blocks; step 3: controlled-gate synthesis). The expected outputs below were checked against Qiskit's `control(1)` of the input (exactly equal, global phase included). The control qubit is the new last wire, index `total_qbits`.

Click a payload to expand it. Each JSON block is the same as its file and can be copied straight into a request body.

<details>
<summary>1. Self-inverse gate cancellation (<i>Same gate twice</i>) — <code>payloads/01_self_inverse.json</code></summary>

- **Tests:** Same gate twice: `h h`, `z z`, `cx cx` cancel
- **Qubits:** 3 · **Gates in:** 7 · **Removed (step 1):** 6 · **Blocks (step 2):** 0
- **Uncontrolled out:** 0 · **Controlled out:** 1
- **Expected output:** `cx[3,1]`

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/01_self_inverse_input.png" width="380"></td>
<td><img src="results/payload_live/01_self_inverse_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 3,
  "gates": [
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "z", "qbits_index": [2]},
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "z", "qbits_index": [2]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cx", "qbits_index": [0, 1]}
  ]
}
```

</details>

<details>
<summary>2. Conjugate-pair cancellation (<i>Gate and its inverse</i>) — <code>payloads/02_conjugate_pair.json</code></summary>

- **Tests:** Gate and its inverse: `t tdg`, `s sdg` cancel
- **Qubits:** 3 · **Gates in:** 5 · **Removed (step 1):** 4 · **Blocks (step 2):** 0
- **Uncontrolled out:** 0 · **Controlled out:** 1
- **Expected output:** `cx[3,1]`

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/02_conjugate_pair_input.png" width="380"></td>
<td><img src="results/payload_live/02_conjugate_pair_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 3,
  "gates": [
    {"gate_name": "t", "qbits_index": [0]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "s", "qbits_index": [2]},
    {"gate_name": "tdg", "qbits_index": [0]},
    {"gate_name": "sdg", "qbits_index": [2]}
  ]
}
```

</details>

<details>
<summary>3. Rotation / phase merging (<i>Two rotations</i>) — <code>payloads/03_rotation_phase.json</code></summary>

- **Tests:** three `p` sum to 2π (removed); four `rx` merge into one `rx(−π/2)`
- **Qubits:** 3 · **Gates in:** 8 · **Removed (step 1):** 6 · **Blocks (step 2):** 0
- **Uncontrolled out:** 0 · **Controlled out:** 2
- **Expected output:** `cx[3,1] crx[3,2]`

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/03_rotation_phase_input.png" width="380"></td>
<td><img src="results/payload_live/03_rotation_phase_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 3,
  "gates": [
    {"gate_name": "p", "qbits_index": [0], "params": [1.5707963267948966]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "rx", "qbits_index": [2], "params": [0.7853981633974483]},
    {"gate_name": "p", "qbits_index": [0], "params": [1.5707963267948966]},
    {"gate_name": "rx", "qbits_index": [2], "params": [0.7853981633974483]},
    {"gate_name": "p", "qbits_index": [0], "params": [3.141592653589793]},
    {"gate_name": "rx", "qbits_index": [2], "params": [-1.5707963267948966]},
    {"gate_name": "rx", "qbits_index": [2], "params": [-1.5707963267948966]}
  ]
}
```

</details>

<details>
<summary>4. Compute–action–uncompute (<i>Mirror order</i>) — <code>payloads/04_compute_act_uncompute.json</code></summary>

- **Tests:** Mirror order U · A · U†; only the 4 CNOTs are controlled
- **Qubits:** 4 · **Gates in:** 20 · **Removed (step 1):** 0 · **Blocks (step 2):** 2
- **Uncontrolled out:** 16 · **Controlled out:** 4
- **Expected output:** 4 × `ccx`, 16 gates copied

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/04_compute_act_uncompute_input.png" width="380"></td>
<td><img src="results/payload_live/04_compute_act_uncompute_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 4,
  "gates": [
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "y", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cx", "qbits_index": [2, 3]},
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "y", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]},
    {"gate_name": "z", "qbits_index": [0]},
    {"gate_name": "y", "qbits_index": [1]},
    {"gate_name": "h", "qbits_index": [2]},
    {"gate_name": "x", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cx", "qbits_index": [2, 3]},
    {"gate_name": "z", "qbits_index": [0]},
    {"gate_name": "y", "qbits_index": [1]},
    {"gate_name": "h", "qbits_index": [2]},
    {"gate_name": "x", "qbits_index": [3]}
  ]
}
```

</details>

<details>
<summary>5. Reordered-inverse block (<i>Different order</i>) — <code>payloads/05_reordered_inverse.json</code></summary>

- **Tests:** U† has the right gates in another order
- **Qubits:** 4 · **Gates in:** 22 · **Removed (step 1):** 2 · **Blocks (step 2):** 3
- **Uncontrolled out:** 14 · **Controlled out:** 6
- **Expected output:** 4 × `ccx`, 2 × `cz`

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/05_reordered_inverse_input.png" width="380"></td>
<td><img src="results/payload_live/05_reordered_inverse_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 4,
  "gates": [
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "s", "qbits_index": [2]},
    {"gate_name": "t", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cx", "qbits_index": [2, 3]},
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "sdg", "qbits_index": [2]},
    {"gate_name": "tdg", "qbits_index": [3]},
    {"gate_name": "rx", "qbits_index": [0], "params": [1.5707963267948966]},
    {"gate_name": "y", "qbits_index": [1]},
    {"gate_name": "z", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "z", "qbits_index": [2]},
    {"gate_name": "rx", "qbits_index": [0], "params": [-1.5707963267948966]},
    {"gate_name": "y", "qbits_index": [1]},
    {"gate_name": "h", "qbits_index": [2]},
    {"gate_name": "cx", "qbits_index": [2, 3]},
    {"gate_name": "h", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]}
  ]
}
```

</details>

<details>
<summary>6. Block detection (<i>Gates in between</i>) — <code>payloads/06_commuting_blocks.json</code></summary>

- **Tests:** `s` on q2 moves past two gates to reach the action
- **Qubits:** 4 · **Gates in:** 21 · **Removed (step 1):** 4 · **Blocks (step 2):** 1
- **Uncontrolled out:** 6 · **Controlled out:** 11
- **Expected output:** 11 controlled gates

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/06_commuting_blocks_input.png" width="380"></td>
<td><img src="results/payload_live/06_commuting_blocks_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 4,
  "gates": [
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "s", "qbits_index": [2]},
    {"gate_name": "h", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cx", "qbits_index": [2, 3]},
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "cz", "qbits_index": [2, 3]},
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "sdg", "qbits_index": [2]},
    {"gate_name": "h", "qbits_index": [3]},
    {"gate_name": "x", "qbits_index": [0]},
    {"gate_name": "s", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]},
    {"gate_name": "cx", "qbits_index": [1, 2]},
    {"gate_name": "cx", "qbits_index": [0, 3]},
    {"gate_name": "h", "qbits_index": [1]},
    {"gate_name": "sdg", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]}
  ]
}
```

</details>

<details>
<summary>7. Nested compute/uncompute (<i>Blocks inside blocks</i>) — <code>payloads/07_nested_blocks.json</code></summary>

- **Tests:** Inner block found in round 1, outer block in round 2
- **Qubits:** 3 · **Gates in:** 7 · **Removed (step 1):** 0 · **Blocks (step 2):** 2
- **Uncontrolled out:** 6¹ · **Controlled out:** 3
- **Expected output:** `ccz`, 2 × `ccx`

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/07_nested_blocks_input.png" width="380"></td>
<td><img src="results/payload_live/07_nested_blocks_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 3,
  "gates": [
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "cz", "qbits_index": [0, 1]},
    {"gate_name": "x", "qbits_index": [2]},
    {"gate_name": "cx", "qbits_index": [1, 2]},
    {"gate_name": "x", "qbits_index": [2]},
    {"gate_name": "cy", "qbits_index": [0, 1]},
    {"gate_name": "h", "qbits_index": [0]}
  ]
}
```

</details>

<details>
<summary>8. Controlled-gate synthesis (<i>No block</i>) — <code>payloads/08_controlled_synthesis.json</code></summary>

- **Tests:** No block: every gate type gets its controlled version
- **Qubits:** 4 · **Gates in:** 17 · **Removed (step 1):** 0 · **Blocks (step 2):** 0
- **Uncontrolled out:** 0 · **Controlled out:** 17
- **Expected output:** every gate controlled

<table><tr><th>Input</th><th>Output (control on the last wire)</th></tr><tr>
<td><img src="results/payload_live/08_controlled_synthesis_input.png" width="380"></td>
<td><img src="results/payload_live/08_controlled_synthesis_result.png" width="420"></td>
</tr></table>

```json
{
  "total_qbits": 4,
  "gates": [
    {"gate_name": "h", "qbits_index": [0]},
    {"gate_name": "x", "qbits_index": [1]},
    {"gate_name": "y", "qbits_index": [2]},
    {"gate_name": "z", "qbits_index": [3]},
    {"gate_name": "s", "qbits_index": [0]},
    {"gate_name": "sdg", "qbits_index": [1]},
    {"gate_name": "t", "qbits_index": [2]},
    {"gate_name": "tdg", "qbits_index": [3]},
    {"gate_name": "rx", "qbits_index": [0], "params": [1.5707963267948966]},
    {"gate_name": "ry", "qbits_index": [1], "params": [0.7853981633974483]},
    {"gate_name": "rz", "qbits_index": [2], "params": [3.141592653589793]},
    {"gate_name": "p", "qbits_index": [3], "params": [1.0471975511965976]},
    {"gate_name": "cx", "qbits_index": [0, 1]},
    {"gate_name": "cz", "qbits_index": [1, 2]},
    {"gate_name": "swap", "qbits_index": [2, 3]},
    {"gate_name": "ccx", "qbits_index": [0, 1, 2]},
    {"gate_name": "mcx", "qbits_index": [0, 1, 2, 3]}
  ]
}
```

</details>

“Uncontrolled out” counts output gates without the control wire. For every case except #7 this equals the gates of U and U†.
¹ #7: 4 gates are in U and U† (h, x, x, h). The other 2 (`sdg[1]`, `s[1]`) come from writing controlled `cy` (`ccy`, which has no Qiskit name) as `sdg · ccx · s` on the target.

These eight payloads are separate from the eight scripted benchmark circuits in `test/` above: the scripts measure cost at several sizes, the payloads are for quick live checks of each optimiser feature.

Live test with the server running (`./run.sh`):

```bash
# text output (optimised, controlled gate list)
curl -X POST http://127.0.0.1:8000/api/optmize \
  -H "Content-Type: application/json" \
  -d @payloads/01_self_inverse.json

# image of the optimised circuit
curl -X POST http://127.0.0.1:8000/api/optmize/image \
  -H "Content-Type: application/json" \
  -d @payloads/01_self_inverse.json --output self_inverse.png

# all eight: input image, optimised image and gate list
mkdir -p out
for f in payloads/*.json; do
  n=$(basename "$f" .json)
  curl -s -X POST http://127.0.0.1:8000/api/draw-circuit/ -H "Content-Type: application/json" -d @"$f" -o "out/${n}_input.png"
  curl -s -X POST http://127.0.0.1:8000/api/optmize/image -H "Content-Type: application/json" -d @"$f" -o "out/${n}_result.png"
  echo "== $n"; curl -s -X POST http://127.0.0.1:8000/api/optmize -H "Content-Type: application/json" -d @"$f"; echo
done
```

#### Live compose payload

`payloads/compose/` holds payloads for `/api/compose` (see [Compose payload](#compose-payload)). They are kept out of `payloads/*.json` so the loop above does not post them to `/api/optmize`. `/api/compose` returns a PNG only.

<details>
<summary>9. Two optimised parts on shared wires — <code>payloads/compose/01_two_parts.json</code></summary>

- **Tests:** two parts, each optimised and controlled, then joined on one 10-wire circuit. Wires 0 and 1 are shared, so part 2 acts on them after part 1.
- **Part 1:** 6 qubits on wires 0–5, control on wire 6 · **Gates in:** 30 · **Removed (step 1):** 19 · **Blocks (step 2):** 1 (`t[1] … tdg[1]` left uncontrolled) · **Gates out:** 11, 9 controlled
- **Part 2:** 4 qubits on wires 0, 1, 7, 8, control on wire 9 · **Gates in:** 30 · **Removed (step 1):** 23 · **Blocks (step 2):** 0 · **Gates out:** 7, all controlled
- **Expected output (part wires):** part 1 `crz[6,0] crx[6,4] t[1] ccx[6,1,3] mcx[6,0,5,3] cs[6,2] ccx[6,3,4] cx[6,3] crz[6,5] mcx[6,0,4,1] tdg[1]`; part 2 `cp[4,1] mcx[4,0,1,3] mcx[4,1,3,0] cry[4,2] cp[4,1] cz[4,3] ch[4,3]`
- **Check:** the composed 18-gate circuit equals each part's Qiskit `control(1)` placed on the same wires (exact, global phase included); see [Verifying the payloads](#verifying-the-payloads)

```json
{
  "total_qbits": 10,
  "optimize": true,
  "parts": [
    {
      "total_qbits": 6,
      "qubit_map": [0, 1, 2, 3, 4, 5, 6],
      "gates": [
        {"gate_name": "rz", "qbits_index": [0], "params": [-1.661]},
        {"gate_name": "rz", "qbits_index": [0], "params": [1.419]},
        {"gate_name": "rx", "qbits_index": [4], "params": [-0.468]},
        {"gate_name": "rx", "qbits_index": [4], "params": [-2.821]},
        {"gate_name": "rx", "qbits_index": [4], "params": [-1.688]},
        {"gate_name": "rx", "qbits_index": [4], "params": [0.032]},
        {"gate_name": "t", "qbits_index": [1]},
        {"gate_name": "y", "qbits_index": [4]},
        {"gate_name": "y", "qbits_index": [4]},
        {"gate_name": "cx", "qbits_index": [1, 3]},
        {"gate_name": "x", "qbits_index": [1]},
        {"gate_name": "x", "qbits_index": [1]},
        {"gate_name": "ccx", "qbits_index": [0, 5, 3]},
        {"gate_name": "s", "qbits_index": [2]},
        {"gate_name": "cx", "qbits_index": [3, 4]},
        {"gate_name": "x", "qbits_index": [3]},
        {"gate_name": "rz", "qbits_index": [5], "params": [-1.846]},
        {"gate_name": "rz", "qbits_index": [5], "params": [-2.583]},
        {"gate_name": "rz", "qbits_index": [5], "params": [0.968]},
        {"gate_name": "rz", "qbits_index": [5], "params": [1.638]},
        {"gate_name": "ccx", "qbits_index": [0, 3, 2]},
        {"gate_name": "ccx", "qbits_index": [0, 3, 2]},
        {"gate_name": "tdg", "qbits_index": [2]},
        {"gate_name": "t", "qbits_index": [2]},
        {"gate_name": "y", "qbits_index": [1]},
        {"gate_name": "z", "qbits_index": [1]},
        {"gate_name": "z", "qbits_index": [1]},
        {"gate_name": "y", "qbits_index": [1]},
        {"gate_name": "ccx", "qbits_index": [0, 4, 1]},
        {"gate_name": "tdg", "qbits_index": [1]}
      ]
    },
    {
      "total_qbits": 4,
      "qubit_map": [0, 1, 7, 8, 9],
      "gates": [
        {"gate_name": "t", "qbits_index": [1]},
        {"gate_name": "ccx", "qbits_index": [0, 1, 3]},
        {"gate_name": "z", "qbits_index": [0]},
        {"gate_name": "z", "qbits_index": [0]},
        {"gate_name": "z", "qbits_index": [2]},
        {"gate_name": "y", "qbits_index": [2]},
        {"gate_name": "y", "qbits_index": [2]},
        {"gate_name": "z", "qbits_index": [2]},
        {"gate_name": "ccx", "qbits_index": [1, 3, 0]},
        {"gate_name": "ry", "qbits_index": [2], "params": [-2.621]},
        {"gate_name": "ry", "qbits_index": [2], "params": [1.943]},
        {"gate_name": "ry", "qbits_index": [2], "params": [2.456]},
        {"gate_name": "ry", "qbits_index": [2], "params": [-1.187]},
        {"gate_name": "h", "qbits_index": [1]},
        {"gate_name": "z", "qbits_index": [1]},
        {"gate_name": "z", "qbits_index": [1]},
        {"gate_name": "h", "qbits_index": [1]},
        {"gate_name": "h", "qbits_index": [3]},
        {"gate_name": "h", "qbits_index": [3]},
        {"gate_name": "t", "qbits_index": [1]},
        {"gate_name": "tdg", "qbits_index": [3]},
        {"gate_name": "t", "qbits_index": [3]},
        {"gate_name": "cx", "qbits_index": [3, 2]},
        {"gate_name": "cx", "qbits_index": [3, 2]},
        {"gate_name": "h", "qbits_index": [2]},
        {"gate_name": "y", "qbits_index": [2]},
        {"gate_name": "y", "qbits_index": [2]},
        {"gate_name": "h", "qbits_index": [2]},
        {"gate_name": "z", "qbits_index": [3]},
        {"gate_name": "h", "qbits_index": [3]}
      ]
    }
  ]
}
```

</details>

```bash
curl -X POST http://127.0.0.1:8000/api/compose \
  -H "Content-Type: application/json" \
  -d @payloads/compose/01_two_parts.json --output compose_two_parts.png
```

**Composed output** (18 gates on 10 wires; part 2's local wires 0, 1, 2, 3, 4 become 0, 1, 7, 8, 9):

- Part 1 (control wire 6): `crz[6,0] crx[6,4] t[1] ccx[6,1,3] mcx[6,0,5,3] cs[6,2] ccx[6,3,4] cx[6,3] crz[6,5] mcx[6,0,4,1] tdg[1]`
- Part 2 (control wire 9): `cp[9,1] mcx[9,0,1,8] mcx[9,1,8,0] cry[9,7] cp[9,1] cz[9,8] ch[9,8]`

![Composed circuit from payloads/compose/01_two_parts.json](results/payload_live/compose_01_two_parts.png)

#### Verifying the payloads

One script checks every payload end to end (Django test client, no server needed):

```bash
python3 scripts/verify/verify_all.py
```

For each payload it posts the JSON to the API and compares the returned circuit with Qiskit's `control(1)` of the input (exact unitary, global phase included). For `/api/compose`, which returns only a PNG, it captures the composed circuit inside the endpoint just before drawing. It also checks the explicit expected-output lists in this README (payloads 1–3 and the compose payload). For payloads 4–8 the README gives counts instead of a list; the script prints `readme_list=n/a` for them, and the counts in the table below are its printed `out` and `ctrl` values. It ends with `ALL VERIFIED` when everything matches.

| Payload | HTTP | Gates out | Controlled | Output exact | README list |
|---|---|---|---|---|---|
| 1. `01_self_inverse` | 200 | 1 | 1 | yes | matches |
| 2. `02_conjugate_pair` | 200 | 1 | 1 | yes | matches |
| 3. `03_rotation_phase` | 200 | 2 | 2 | yes | matches |
| 4. `04_compute_act_uncompute` | 200 | 20 | 4 | yes | counts match |
| 5. `05_reordered_inverse` | 200 | 20 | 6 | yes | counts match |
| 6. `06_commuting_blocks` | 200 | 17 | 11 | yes | counts match |
| 7. `07_nested_blocks` | 200 | 9 | 3 | yes | counts match |
| 8. `08_controlled_synthesis` | 200 | 17 | 17 | yes | counts match |
| 9. `compose/01_two_parts` | 200 | 18 | 16 | yes | matches |

`results/payload_live/` holds the saved API responses and images (`<name>.json`, `<name>_input.png`, `<name>_result.png`). The check scripts are in `scripts/verify/`. They use only files in this repo and the Django test client, so they need no running server. Run them from the repo root:

| Script | Checks | Command |
|---|---|---|
| `verify_all.py` | every payload end to end (above) | `python3 scripts/verify/verify_all.py` |
| `verify.py` | the saved `/api/optmize` responses | `python3 scripts/verify/verify.py results/payload_live` |
| `verify_compose.py` | each compose part on its own | `python3 scripts/verify/verify_compose.py` |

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
| `./run_benchmarks.sh` | none → all benchmarks + analysis; `<name> …` → only those benchmarks; `--analysis` → analysis only; `--print-flags` → print pinned commands; `--help` → usage. Unknown names stop the run before anything starts. Uses `venv/bin/python`, else `python3` |
| `venv/bin/python run_all.py` | none (all benchmarks, same pinned flags; runs with the Python that starts it) |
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
├── payload_live/                             live payload responses and images
└── logs/                                     local run logs (git-ignored)
```

Re-running a benchmark overwrites its CSV in place; use `git diff results/` to
see what changed between runs.
The report's timing tables come from the committed CSVs, so a rerun changes only
`median_build_ms` there. Keep the committed files (`git checkout -- results/`) or
write elsewhere with `--csv PATH` to keep the report and `results/` in step.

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
payloads/                         JSON payloads for live benchmark testing (eight circuits; compose/ for /api/compose)
analysis/                         Result analysis scripts
results/                          Benchmark and analysis outputs
scripts/verify/                   Payload checks (verify_all, verify, verify_compose)
docs/images/                      README figures (method examples, benchmark circuits, rotation period plot)
instructions.py                   Gate rule tables (inverse map, rotation gates)
setup_env.sh, run.sh              Environment setup / server start
run_benchmarks.sh, run_all.py     Benchmark runners
```
