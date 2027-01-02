#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset PYTHONPATH UV_NO_SYNC
source scripts/test-scope.sh
python3 scripts/check_open_boundary.py src sdk pyproject.toml
uv lock --check
uv sync --frozen  # NOSONAR: locked dependencies; the project itself builds once here
uv run --no-sync --no-build --with mypy==2.5.0 --with types-python-dateutil==2.9.0.20261218 \
  mypy --config-file sdk/rest/python/pyproject.toml sdk/rest/python/openapi_client
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
uv run --no-sync pytest "${sdk_test_selection[@]}" --junitxml="$scratch/source.xml"
uv run --no-sync pytest -q tests_tools
uv build --out-dir "$scratch/dist"
python3 scripts/verify_sdist.py "$scratch/dist"
uv run --no-sync python scripts/verify_wheel.py "$scratch/dist"
uv export --frozen --no-emit-project --format requirements-txt --output-file "$scratch/requirements.txt" >/dev/null
uv venv --python 3.13 "$scratch/venv"
uv pip sync --python "$scratch/venv/bin/python" "$scratch/requirements.txt"
uv pip install --python "$scratch/venv/bin/python" --constraint "$scratch/requirements.txt" "$scratch"/dist/*.whl
cp -R tests "$scratch/"
mkdir -p "$scratch/sdk" "$scratch/scripts/sdk-gen"
cp -R sdk/openapi sdk/rest sdk/auth "$scratch/sdk/"
cp scripts/sdk-gen/check_breaking.py scripts/sdk-gen/allowed-removals.json "$scratch/scripts/sdk-gen/"
(cd "$scratch" && "$scratch/venv/bin/python" -I -m pytest -c /dev/null -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function tests "${sdk_test_selection[@]}" --junitxml="$scratch/wheel.xml")
# Rebuild from the sdist; a checkout must not supply omitted package files.
uv run --no-sync python - "$scratch" <<'PY'
import pathlib, sys, tarfile
root = pathlib.Path(sys.argv[1])
with tarfile.open(next((root / 'dist').glob('*.tar.gz'))) as archive:
    archive.extractall(root / 'sdist', filter='data')
PY
uv build --wheel "$scratch"/sdist/* --out-dir "$scratch/rebuilt"
uv run --no-sync python scripts/verify_wheel.py "$scratch/rebuilt"
python3 - "$scratch"/dist/*.whl "$scratch"/rebuilt/*.whl <<'CHECK'
from sys import argv
from zipfile import ZipFile

with ZipFile(argv[1]) as fresh, ZipFile(argv[2]) as rebuilt:
    def payload(archive):
        return [name for name in sorted(archive.namelist()) if ".dist-info/" not in name]

    names = payload(fresh)
    if names != payload(rebuilt) or any(fresh.read(name) != rebuilt.read(name) for name in names):
        raise SystemExit("The rebuilt wheel differs from the fresh wheel")
CHECK
uv pip install --python "$scratch/venv/bin/python" --constraint "$scratch/requirements.txt" --reinstall "$scratch"/rebuilt/*.whl
uv pip check --python "$scratch/venv/bin/python"
(cd "$scratch" && "$scratch/venv/bin/python" -I -m pytest -c /dev/null -o asyncio_mode=auto -o asyncio_default_fixture_loop_scope=function tests "${sdk_test_selection[@]}" --junitxml="$scratch/sdist.xml")

# Retain the exact validated bytes for the release channel; never rebuild them.
if [[ -n "${RELEASE_ARTIFACT_DIR:-}" ]]; then
  mkdir -p "$RELEASE_ARTIFACT_DIR"
  cp "$scratch/dist"/* "$RELEASE_ARTIFACT_DIR/"
fi

python3 scripts/verify-test-results.py "$scratch/source.xml" "$scratch/wheel.xml" "$scratch/sdist.xml"
if [[ -n "${TEST_EVIDENCE_DIR:-}" ]]; then
  mkdir -p "$TEST_EVIDENCE_DIR"
  cp "$scratch"/*.xml "$TEST_EVIDENCE_DIR/"
fi
