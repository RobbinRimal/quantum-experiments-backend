#!/bin/bash
# Run every benchmark in test/ and the two analysis scripts in analysis/.
#
#   ./run_benchmarks.sh              all 8 benchmarks + analysis
#   ./run_benchmarks.sh cdkm mcx     only these benchmarks (no analysis)
#   ./run_benchmarks.sh --analysis   only the analysis scripts
#
# Benchmark CSVs are written to the backend root, analysis CSVs to analysis/.
# --extra-qiskit is always passed so each size runs 7 methods x 2 levels
# (14 equivalence checks), matching the CSVs used in the report.

set -u
cd "$(dirname "$0")"

if [ -x venv/bin/python ]; then
    PY=venv/bin/python
else
    PY=python3
    echo "venv/bin/python not found, using $(command -v python3)"
fi
"$PY" -c "import qiskit; print('Python', __import__('sys').version.split()[0], '| Qiskit', qiskit.__version__)" || {
    echo "Qiskit is not installed for $PY. Run ./setup_env.sh first."
    exit 1
}

ALL="cdkm vbe_adder qft_adder qft mcx grover_iterate heisenberg quantum_volume"
RUN_ANALYSIS=1
if [ "$#" -gt 0 ]; then
    if [ "$1" = "--analysis" ]; then
        ALL=""
    else
        ALL="$*"
        RUN_ANALYSIS=0
    fi
fi

failed=()
for name in $ALL; do
    script="test/test_${name}_benchmark.py"
    if [ ! -f "$script" ]; then
        echo "No such benchmark: $script"
        failed+=("$name")
        continue
    fi
    echo
    echo "=== $name"
    "$PY" "$script" --extra-qiskit || failed+=("$name")
done

if [ "$RUN_ANALYSIS" = 1 ]; then
    for script in analysis/structure_analysis.py analysis/scaling_timing.py; do
        echo
        echo "=== $script"
        "$PY" "$script" || failed+=("$script")
    done
fi

echo
if [ "${#failed[@]}" -eq 0 ]; then
    echo "All runs finished."
else
    echo "Failed: ${failed[*]}"
    exit 1
fi
