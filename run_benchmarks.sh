#!/bin/bash
# Run every benchmark in test/ and the two analysis scripts in analysis/.
#
#   ./run_benchmarks.sh              all 8 benchmarks + analysis
#   ./run_benchmarks.sh cdkm mcx     only these benchmarks (no analysis)
#   ./run_benchmarks.sh --analysis   only the analysis scripts
#   ./run_benchmarks.sh --print-flags   show the exact command per benchmark
#   ./run_benchmarks.sh --help          show this help
#
# Benchmark results go to results/benchmarks/<name>/, analysis CSVs to
# results/analysis/.
# Every benchmark is run with the exact flags that produced the committed
# CSVs in results/ (see report_flags below), so a rerun reproduces the same
# sizes, methods and CNOT/depth numbers. Only median_build_ms changes between
# runs (wall-clock timing).

set -u
cd "$(dirname "$0")"

ALL="cdkm vbe_adder qft_adder qft mcx grover_iterate heisenberg quantum_volume"

# Flags used for the report CSVs. --extra-qiskit gives 7 methods x 2 levels
# (14 equivalence checks per size). Change these only together with results/.
COMMON_FLAGS="--extra-qiskit --repeats 5"
report_flags() {
    case "$1" in
        cdkm)           echo "--qubits 4 6 8 --min-gates 0" ;;
        vbe_adder)      echo "--bits 1 2 3" ;;
        qft_adder)      echo "--bits 2 3 4" ;;
        qft)            echo "--qubits 4 6 8" ;;
        mcx)            echo "--controls 3 4 5" ;;
        grover_iterate) echo "--qubits 3 4 5 6 7" ;;
        heisenberg)     echo "--qubits 4 6 8" ;;
        quantum_volume) echo "--qubits 4 6 8" ;;
        *)              echo "" ;;
    esac
}

case "${1:-}" in
    -h|--help)
        sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
        echo
        echo "Benchmark names: $ALL"
        exit 0
        ;;
esac

# ./run_benchmarks.sh --print-flags : show the command for each benchmark.
if [ "${1:-}" = "--print-flags" ]; then
    for name in $ALL; do
        echo "test/test_${name}_benchmark.py $COMMON_FLAGS $(report_flags "$name")"
    done
    exit 0
fi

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
RUN_ANALYSIS=1
if [ "$#" -gt 0 ]; then
    if [ "$1" = "--analysis" ]; then
        if [ "$#" -gt 1 ]; then
            echo "--analysis takes no other arguments."
            exit 2
        fi
        ALL=""
    else
        # Check every name before starting: a typo should not surface only
        # after the earlier benchmarks have run.
        for name in "$@"; do
            if [ ! -f "test/test_${name}_benchmark.py" ]; then
                echo "No such benchmark: $name"
                echo "Choose from: $ALL"
                exit 2
            fi
        done
        ALL="$*"
        RUN_ANALYSIS=0
    fi
fi

# Print progress as it happens, also when the output is piped to tee or a file.
export PYTHONUNBUFFERED=1

failed=()
for name in $ALL; do
    script="test/test_${name}_benchmark.py"
    echo
    echo "=== $name"
    flags="$COMMON_FLAGS $(report_flags "$name")"
    echo "flags: $flags"
    start=$SECONDS
    # shellcheck disable=SC2086
    "$PY" "$script" $flags || failed+=("$name")
    echo "($name took $((SECONDS - start)) s)"
done

if [ "$RUN_ANALYSIS" = 1 ]; then
    for script in analysis/structure_analysis.py analysis/scaling_timing.py; do
        echo
        echo "=== $script"
        start=$SECONDS
        "$PY" "$script" || failed+=("$script")
        echo "($script took $((SECONDS - start)) s)"
    done
fi

echo
if [ "${#failed[@]}" -eq 0 ]; then
    echo "All runs finished."
else
    echo "Failed: ${failed[*]}"
    exit 1
fi
