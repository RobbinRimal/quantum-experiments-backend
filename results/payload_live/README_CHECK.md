# README + payload check — 2026-12-20

## Live API test (fresh run)

Server: `python3 manage.py runserver` (system Python; `venv/` missing so `./run.sh` fails — run `./setup_env.sh` first or use system python3).

| Payload | draw-circuit | optmize/image | optmize | Gates in→out | Controlled | Exact vs Qiskit `control(1)` |
|---|---|---|---|---|---|---|
| 01_self_inverse | 200 | 200 | 200 | 7→1 | 1 | yes |
| 02_conjugate_pair | 200 | 200 | 200 | 5→1 | 1 | yes |
| 03_rotation_phase | 200 | 200 | 200 | 8→2 | 2 | yes |
| 04_compute_act_uncompute | 200 | 200 | 200 | 20→20 | 4 | yes |
| 05_reordered_inverse | 200 | 200 | 200 | 22→20 | 6 | yes |
| 06_commuting_blocks | 200 | 200 | 200 | 21→17 | 11 | yes |
| 07_nested_blocks | 200 | 200 | 200 | 7→9 | 3 | yes |
| 08_controlled_synthesis | 200 | 200 | 200 | 17→17 | 17 | yes |
| compose/01_two_parts → `/api/compose` | — | — | — | 60→18 | 16 | yes (each part + composed) |

All 17 returned PNGs are valid images. Every figure in the README matches the live output.

## README structure

- Numbering 1–8 (optimiser payloads) + 9 (compose) is sequential; every `<code>` path exists.
- Each JSON block in the README matches its file exactly (checked by parsing both).
- Gates in / removed / uncontrolled / controlled / expected output match API output for all 9.

## Fixes applied

1. Footnote `¹ #7 …` had no blank line before it, so it rendered in the same paragraph as the "Uncontrolled out" note. Added a blank line.
2. Two headings were both called "Compose payload" (`### …` under API, `#### …` under live payloads). Renamed the second to `#### Live compose payload`. The link `#compose-payload` still points to the API schema section.

## Notes (not changed)

- Compose entry is numbered "9." but its file is `compose/01_two_parts.json`. Fine as is; rename to "C1." if you want numbers to match files.
- `verify_compose.py` calls the optimiser directly, not over HTTP; the HTTP compose call was checked separately (200 + valid PNG).
- Rerun: `python3 results/payload_live/verify.py <dir with /api/optmize responses>` and `python3 results/payload_live/verify_compose.py`.

---

# Benchmark results vs `~/Documents/test_cases_quantum/test_interpret/` — 2026-12-20

## 1. Committed files (backend `results/`) vs test_cases tables

All 15 shared files are **byte-identical**, timings included:
8 × `<name>_benchmark.csv`, `structure.csv`, `gate_cost.csv`, `scaling.csv`,
`heisenberg/mcx/qft_benchmark_interpretation.txt`, `quantum_volume_benchmark_interpretation.csv`.
LaTeX tables built by `test_interpret/generate_latex_report.py` therefore come out the same from either folder.

## 2. Fresh rerun with current backend scripts (pinned flags, `--csv` to scratch)

The scripts were refactored between the folders (`--extra-qiskit`, new output paths), so all 8 were rerun with `./run_benchmarks.sh --print-flags` commands.

| Benchmark | Rows | Diffs vs test_cases (excl. `median_build_ms`) | Equivalent | Run time |
|---|---|---|---|---|
| cdkm | 42 | 0 | 42/42 | 19 s |
| vbe_adder | 42 | 0 | 42/42 | 457 s |
| qft_adder | 42 | 0 | 42/42 | 36 s |
| qft | 42 | 0 | 42/42 | 47 s |
| mcx | 42 | 0 | 42/42 | 62 s |
| grover_iterate | 70 | 0 | 70/70 | 60 s |
| heisenberg | 42 | 0 | 42/42 | 34 s |
| quantum_volume | 42 | 0 | 42/42 | 60 s |

CNOT counts, depths, reductions and equivalence all reproduce exactly. Only wall-clock timing changes (e.g. mcx 2.624–13.777 ms vs 2.623–13.804 ms), which also changes the timing sentence in the interpretation files and `build_time_ratio_ours_over_qiskit` in the QV interpretation CSV. This matches the README's reproducibility claim.

## 3. Loose ends

- `results/benchmarks/vbe_adder/vbe_adder_benchmark_interpretation.csv` is committed but has no counterpart in test_cases, and the current `test/test_vbe_adder_benchmark.py` does not write it (README table also says "—"). It came from the old stray file `test/test_vbe_adder_benchmark .py` (space in name, untracked, same in both folders). A rerun will never refresh it: either delete it from `results/` or keep it and note it is legacy.
- Delete the stray `test/test_vbe_adder_benchmark .py` to avoid confusion.

---

# End-to-end payload/output verification — 2026-12-20

Script: `python3 results/payload_live/verify_all.py` (Django test client, no server needed). Result: **ALL VERIFIED**.

| Payload | HTTP (draw, image) | Gates out | Controlled | API output == Qiskit `control(1)` (exact, global phase) | README expected list |
|---|---|---|---|---|---|
| 01_self_inverse | 200, 200 | 1 | 1 | yes | matches |
| 02_conjugate_pair | 200, 200 | 1 | 1 | yes | matches |
| 03_rotation_phase | 200, 200 | 2 | 2 | yes | matches |
| 04_compute_act_uncompute | 200, 200 | 20 | 4 | yes | summary (counts match) |
| 05_reordered_inverse | 200, 200 | 20 | 6 | yes | summary (counts match) |
| 06_commuting_blocks | 200, 200 | 17 | 11 | yes | summary (counts match) |
| 07_nested_blocks | 200, 200 | 9 | 3 | yes | summary (counts match) |
| 08_controlled_synthesis | 200, 200 | 17 | 17 | yes | summary (counts match) |
| compose/01_two_parts | 200, valid PNG | 18 | 16 | yes — circuit captured inside `/api/compose` before drawing | gate names + wires match; README circuit exact |

How compose is checked: the `/api/compose` view runs `Optmize` → `compose_circuits` → `draw`. The script hooks `draw` to capture the composed circuit the endpoint actually renders, then compares it with each part's `control(1)` placed on its `qubit_map` wires. The README's "Composed output" gate lists (global wires) are rebuilt as a circuit and compared the same way.
README JSON blocks == payload files (checked earlier, all 9).

---

# Report Chapter 6 tables vs backend `results/` — 2026-12-20

Report: `~/Downloads/Quantum_project_final (1)/Quantum_project_final.md` (latest). Script: `python3 results/payload_live/check_report_tables.py` (path to the report is hard-coded at the top).

**Result: 796 of 796 values match, 0 mismatches.** All 8 circuits, 26 instances.

| Table | What | Values checked |
|---|---|---|
| 6.4, 6.5 | CDKM CNOT / depth at level 3 + savings | 30 |
| 6.6 | CDKM construction time (ms) | 6 |
| 6.7, 6.9 | CDKM variants (L0), all options (L3) | 27 |
| 6.12 | L3 CNOT, best Qiskit, savings, 7 circuits | 138 |
| 6.13 | L3 depth, savings, times, equivalence 14/14 | 161 |
| 6.14 | L0 per size, family totals, all-circuit total (10150 → 5248, 48.3 %) | 245 |
| 6.15 + text | B0 10150 (L0) / 8547 (L3); Ours 4316 vs best Qiskit 7033 (38.6 %) | 5 |
| 6.16 | L3 family sums + W/T/L | 48 |
| 6.18 | L0/L3 savings, uncontrolled share range | 24 |
| 6.19 | smallest/largest saving and time | 40 |
| 6.20 | timing-only scaling run | 72 |

Table 6.17 (gate cost) also matches `results/analysis/gate_cost.csv` (checked by eye). Times match the committed CSVs; a fresh rerun changes them slightly (see section above).

Note: the older LaTeX chapter `quantum_report_final/Layout/Chapters/Benchmark.tex` does **not** match: it has 27 instances (CDKM 10 qubits included) and older quantum-volume numbers (392/372/244 etc.). It is superseded by the md report above.
