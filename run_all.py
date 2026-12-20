"""Run every benchmark with the report flags (no analysis scripts).

The flags are read from run_benchmarks.sh (--print-flags), so both runners
always use the same sizes and options as the committed CSVs in results/.
Prefer ./run_benchmarks.sh, which also runs the analysis scripts.
"""
import shlex
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
listing = subprocess.run(
    ["bash", str(root / "run_benchmarks.sh"), "--print-flags"],
    cwd=root, check=True, capture_output=True, text=True,
).stdout.split("\n")
commands = [shlex.split(line) for line in listing if line.strip()]

failed = []
for script, *flags in commands:
    print(f"\n=== {Path(script).name}  {' '.join(flags)}", flush=True)
    if subprocess.run([sys.executable, script, *flags], cwd=root).returncode != 0:
        failed.append(Path(script).name)

print(f"\n{len(commands) - len(failed)}/{len(commands)} scripts passed")
if failed:
    print("Failed:", *failed, sep="\n  ")
    sys.exit(1)
