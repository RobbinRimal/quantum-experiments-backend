import subprocess, sys
from pathlib import Path

root = Path(__file__).resolve().parent
scripts = sorted((root / "test").glob("test_*_benchmark.py"))

failed = []
for s in scripts:
    print(f"\n=== {s.name}", flush=True)
    if subprocess.run([sys.executable, str(s)], cwd=root).returncode != 0:
        failed.append(s.name)

print(f"\n{len(scripts) - len(failed)}/{len(scripts)} scripts passed")
if failed:
    print("Failed:", *failed, sep="\n  ")
    sys.exit(1)