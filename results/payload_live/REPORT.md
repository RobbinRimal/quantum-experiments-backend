# Live payload check — 2026-12-20

Server: `python3 manage.py runserver` (system Python 3.14, Django 6.1.1, Qiskit 2.5.2).
Note: `venv/` missing, so `./run.sh` fails (`venv/bin/python: no such file`). Run `./setup_env.sh` or use system python3.

Each of the 8 payloads posted to `/api/optmize`, `/api/optmize/image`, `/api/draw-circuit/`: all 24 calls HTTP 200.

Verification (`verify.py`): output circuit vs Qiskit `control(1)` of input, unitary compared exactly (global phase included).

| Payload | Gates in | Gates out | Controlled | README expected | Matches README | Unitary exact |
|---|---|---|---|---|---|---|
| 01_self_inverse | 7 | 1 | 1 | `cx[3,1]` | yes | yes |
| 02_conjugate_pair | 5 | 1 | 1 | `cx[3,1]` | yes | yes |
| 03_rotation_phase | 8 | 2 | 2 | `cx[3,1] crx[3,2]` | yes | yes |
| 04_compute_act_uncompute | 20 | 20 | 4 | 4 × ccx, 16 copied | yes | yes |
| 05_reordered_inverse | 22 | 20 | 6 | 4 × ccx, 2 × cz | yes | yes |
| 06_commuting_blocks | 21 | 17 | 11 | 11 controlled | yes | yes |
| 07_nested_blocks | 7 | 9 | 3 | ccz, 2 × ccx | yes | yes |
| 08_controlled_synthesis | 17 | 17 | 17 | every gate controlled | yes | yes |

Files here: `<name>.json` (raw `/api/optmize` response), `<name>_input.png`, `<name>_result.png`.
Rerun check: `python3 results/payload_live/verify.py results/payload_live`

## Compose payload — `payloads/compose/01_two_parts.json`

`/api/compose` → HTTP 200, PNG saved as `compose_01_two_parts.png`.
`verify_compose.py`: part 1 (6q, 30→11 gates, 9 controlled) exact; part 2 (4q, 30→7 gates, all controlled) exact; composed 10-wire, 18-gate circuit exact vs each part's `control(1)` on the same wires.
Rerun: `python3 results/payload_live/verify_compose.py`
