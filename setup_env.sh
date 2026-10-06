#!/bin/bash

# Exit instantly if any step fails
set -e

REQUIRED_PY="3.14"   # change this if you ever move to another Python version
cd "$(dirname "$0")"
PROJECT_DIR="$(pwd)"

# --- Enforce the Python version ---
ACTUAL_PY="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [ "$ACTUAL_PY" != "$REQUIRED_PY" ]; then
    echo "❌ python3 is $ACTUAL_PY but this project needs $REQUIRED_PY"
    exit 1
fi

# --- Only build the venv if it's missing or broken ---
# (Deleting it every run is what keeps VS Code losing track of it.)
# Use ./setup_env.sh --rebuild to force a clean one.
if [ "$1" = "--rebuild" ] || [ ! -x venv/bin/python ]; then
    echo "📦 Creating a fresh virtual environment..."
    rm -rf venv
    python3 -m venv venv
else
    echo "✅ Reusing existing virtual environment"
fi

echo "🚀 Installing Django and required frameworks..."
venv/bin/pip install --upgrade pip
venv/bin/pip install django djangorestframework matplotlib qiskit pylatexenc

# --- Tell VS Code which interpreter to use ---
# Writes to this folder AND the parent (your workspace root is ~/quskit),
# and merges into any existing settings.json instead of overwriting it.
echo "⚙️  Pointing VS Code at this venv..."
for dir in "$PROJECT_DIR" "$(dirname "$PROJECT_DIR")"; do
    mkdir -p "$dir/.vscode"
    venv/bin/python - "$dir/.vscode/settings.json" "$PROJECT_DIR/venv/bin/python" <<'PY'
import json, sys
path, interp = sys.argv[1], sys.argv[2]
try:
    with open(path) as f:
        data = json.load(f)
except (FileNotFoundError, json.JSONDecodeError):
    data = {}
data["python.defaultInterpreterPath"] = interp
with open(path, "w") as f:
    json.dump(data, f, indent=4)
PY
done

echo "=== Python & Git Branch ==="
venv/bin/python --version
git branch --show-current || true

echo -e "\n=== Core Django & REST Framework ==="
venv/bin/python -m django --version
venv/bin/python -c "import rest_framework; print('djangorestframework:', rest_framework.__version__)"

echo -e "\n=== Quantum & Graphics Dependencies ==="
venv/bin/python -c "import qiskit; print('qiskit:', qiskit.__version__)"
venv/bin/python -c "import matplotlib; print('matplotlib:', matplotlib.__version__)"
venv/bin/python -c "import pylatexenc; print('pylatexenc: Installed successfully')"

echo "💾 Running database migrations..."
venv/bin/python manage.py migrate

echo "✅ Environment is ready! Starting the server..."
venv/bin/python manage.py runserver