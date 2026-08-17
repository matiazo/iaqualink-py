# HACS Vendored iaqualink Library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a self-contained HACS custom integration that atomically includes a tested `iaqualink-py` revision, supports Home Assistant 2025.9.3/Python 3.13, and discovers and controls ICL lights.

**Architecture:** Keep `flz/iaqualink-py` and `matiazo/ha-iaqualink` as independent source repositories. Make the library relocatable through relative internal imports, then have the integration release workflow vendor an immutable library tag beneath `custom_components/iaqualink/vendor/iaqualink`. HACS installs a release zip containing both layers; the integration never imports the container-global `iaqualink` distribution.

**Tech Stack:** Python 3.13/3.14, pytest, respx, Home Assistant 2025.9.3, HACS `zip_release`, GitHub Actions, `uv`, Docker.

---

## File Structure

### `flz/iaqualink-py`

- `pyproject.toml` — lower the supported Python floor to 3.13 and define the CI test matrix.
- `src/iaqualink/**/*.py` — replace absolute internal imports with package-relative imports and make dynamic system imports relocatable.
- `tests/test_relocatable_package.py` — statically and dynamically prove the package works beneath another namespace.
- `.github/workflows/tests.yml` — run quality and test gates on Python 3.13 and 3.14.

### `matiazo/ha-iaqualink`

- `custom_components/iaqualink/` — standard HACS component layout.
- `custom_components/iaqualink/vendor/__init__.py` — vendored-package namespace.
- `custom_components/iaqualink/vendor/_build.py` — generated library version/commit metadata.
- `custom_components/iaqualink/coordinator.py` — config-entry refresh and availability boundary.
- `custom_components/iaqualink/diagnostics.py` — safe component/library build diagnostics.
- `custom_components/iaqualink/{binary_sensor,climate,light,sensor,switch}.py` — Home Assistant entity adapters.
- `pyproject.toml` — pinned Home Assistant 2025.9.3 integration test environment.
- `library-lock.json` — immutable library tag, commit, and Git tree hash.
- `scripts/update_library_lock.py` — resolve a library tag into the lock.
- `scripts/vendor_library.py` — verify and copy the selected source tree.
- `scripts/build_release.py` — create the HACS release archive.
- `tests/` — lock, vendoring, coordinator, diagnostics, and ICL entity tests.
- `hacs.json` — HACS zip-release metadata.
- `.github/workflows/validate.yml` — component, vendor, and Home Assistant compatibility checks.
- `.github/workflows/release.yml` — build and attach the HACS archive.

---

### Task 1: Make `iaqualink-py` relocatable

**Repository:** `flz/iaqualink-py`

**Files:**
- Create: `tests/test_relocatable_package.py`
- Modify: `src/iaqualink/__init__.py`
- Modify: `src/iaqualink/client.py`
- Modify: `src/iaqualink/device.py`
- Modify: `src/iaqualink/system.py`
- Modify: `src/iaqualink/cli/**/*.py`
- Modify: `src/iaqualink/shared/**/*.py`
- Modify: `src/iaqualink/systems/**/*.py`
- Modify: `src/iaqualink/utils/**/*.py`

- [ ] **Step 1: Write the static failing test**

```python
from __future__ import annotations

import ast
from pathlib import Path

PACKAGE_ROOT = Path(__file__).parents[1] / "src" / "iaqualink"


def test_runtime_modules_do_not_import_top_level_iaqualink() -> None:
    failures: list[str] = []
    for path in PACKAGE_ROOT.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                if node.module == "iaqualink" or (
                    node.module and node.module.startswith("iaqualink.")
                ):
                    failures.append(f"{path.relative_to(PACKAGE_ROOT)}:{node.lineno}")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "iaqualink" or alias.name.startswith("iaqualink."):
                        failures.append(
                            f"{path.relative_to(PACKAGE_ROOT)}:{node.lineno}"
                        )

    assert failures == []
```

- [ ] **Step 2: Run the test and verify the existing imports fail it**

Run:

```powershell
uv run pytest tests/test_relocatable_package.py -q
```

Expected: failure listing absolute imports in `client.py`, `device.py`, system modules, utilities, and CLI modules.

- [ ] **Step 3: Convert internal imports to explicit relative imports**

Apply these rules consistently:

```python
# src/iaqualink/client.py
from .const import AQUALINK_DEVICES_URL
from .exception import AqualinkServiceException
from .system import AqualinkSystem
from .utils.crypto import sign

# src/iaqualink/systems/iaqua/device.py
from ...device import AqualinkLight
from ...exception import AqualinkInvalidParameterException
from .enums import IaquaZoneStatus

# src/iaqualink/systems/iaqua/__init__.py
from . import device, system
```

Convert every result from:

```powershell
rg -n "^(from iaqualink|import iaqualink)" src/iaqualink
```

The command must return no matches when conversion is complete.

- [ ] **Step 4: Make dynamic system registration relative to the current package**

Replace the absolute module-name loop in `src/iaqualink/client.py` with:

```python
for module_name in (
    ".systems.cyclobat.system",
    ".systems.exo.system",
    ".systems.i2d.system",
    ".systems.iaqua.system",
):
    importlib.import_module(module_name, package=__package__)
```

- [ ] **Step 5: Add a dynamic relocation test**

Append to `tests/test_relocatable_package.py`:

```python
import shutil
import subprocess
import sys


def test_package_imports_from_nested_namespace(tmp_path: Path) -> None:
    nested = tmp_path / "custom_components" / "iaqualink" / "vendor"
    package = nested / "iaqualink"
    package.parent.mkdir(parents=True)
    shutil.copytree(PACKAGE_ROOT, package)
    for init_dir in (
        tmp_path / "custom_components",
        tmp_path / "custom_components" / "iaqualink",
        nested,
    ):
        (init_dir / "__init__.py").touch()

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from custom_components.iaqualink.vendor.iaqualink "
                "import AqualinkClient; print(AqualinkClient.__name__)"
            ),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "AqualinkClient"
```

- [ ] **Step 6: Run relocation and targeted library tests**

Run:

```powershell
uv run pytest tests/test_relocatable_package.py tests/test_client.py tests/test_system_base.py -q
```

Expected: all selected tests pass.

- [ ] **Step 7: Commit the relocatable package change**

```powershell
git add src/iaqualink tests/test_relocatable_package.py
git commit -m "refactor: make package relocatable"
```

---

### Task 2: Restore Python 3.13 compatibility

**Repository:** `flz/iaqualink-py`

**Files:**
- Modify: `pyproject.toml`
- Create: `.github/workflows/tests.yml`
- Test: full library suite under Python 3.13 and 3.14

- [ ] **Step 1: Change the declared Python floor**

Update `pyproject.toml`:

```toml
requires-python = ">=3.13"
```

Replace the single Python classifier with:

```toml
"Programming Language :: Python :: 3.13",
"Programming Language :: Python :: 3.14",
```

- [ ] **Step 2: Add the Python matrix workflow**

Create `.github/workflows/tests.yml`:

```yaml
name: Tests

on:
  pull_request:
  push:
    branches: [master]

jobs:
  test:
    runs-on: ubuntu-latest
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.13", "3.14"]
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - uses: astral-sh/setup-uv@v7
        with:
          python-version: ${{ matrix.python-version }}
      - run: uv sync --group dev --group test
      - run: uv run pytest
      - run: uv run mypy src/
      - run: uv run prek run --show-diff-on-failure --all-files
      - run: uv build
      - run: |
          python -m venv .venv-wheel
          .venv-wheel/bin/python -m pip install dist/*.whl
          .venv-wheel/bin/python -c "import iaqualink; from importlib.metadata import version; assert version('iaqualink')"
```

- [ ] **Step 3: Regenerate the lock for Python 3.13**

Run:

```powershell
uv lock
```

Expected: `uv.lock` records the new `requires-python` floor without dropping the Python 3.14 resolution.

- [ ] **Step 4: Run the full local validation with Python 3.13**

Run:

```powershell
uv run --python 3.13 pytest
uv run --python 3.13 mypy src/
uv run --python 3.13 prek run --show-diff-on-failure --all-files
uv build
uv venv --python 3.13 --clear .venv-wheel
uv pip install --python .venv-wheel\Scripts\python.exe (Get-ChildItem dist\*.whl | Select-Object -First 1).FullName
.venv-wheel\Scripts\python.exe -c "import iaqualink; from importlib.metadata import version; assert version('iaqualink')"
```

Expected: all commands exit zero. If a dependency lacks Python 3.13 support, pin the newest compatible release in `pyproject.toml` and regenerate `uv.lock`; do not skip the Python 3.13 job.

- [ ] **Step 5: Run the full local validation with Python 3.14**

Run:

```powershell
uv run --python 3.14 pytest
uv run --python 3.14 mypy src/
```

Expected: both commands exit zero.

- [ ] **Step 6: Commit Python 3.13 support**

```powershell
git add pyproject.toml uv.lock .github/workflows/tests.yml
git commit -m "feat: support Python 3.13"
```

- [ ] **Step 7: Tag the first vendorable library release**

After the library PR is merged to `master` and CI is green:

```powershell
git switch master
git pull --ff-only
git tag -a v0.8.0 -m "iaqualink 0.8.0"
git push origin v0.8.0
```

Expected: GitHub resolves `v0.8.0` to the tested merge commit.

---

### Task 3: Convert `ha-iaqualink` into a standard HACS repository

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Move: `*.py`, `manifest.json`, `strings.json` to `custom_components/iaqualink/`
- Create: `custom_components/iaqualink/vendor/__init__.py`
- Create: `hacs.json`
- Create: `pyproject.toml`
- Modify: `.gitignore`

- [ ] **Step 1: Clone the integration repository in its own project session**

Create or open a project for `matiazo/ha-iaqualink`, then create a worktree session from `main`. Do not nest its checkout inside `iaqualink-py`.

- [ ] **Step 2: Move component files into the HACS layout**

Run from the integration repository:

```powershell
New-Item -ItemType Directory -Force custom_components\iaqualink\vendor | Out-Null
git mv __init__.py binary_sensor.py climate.py config_flow.py const.py entity.py light.py manifest.json sensor.py strings.json switch.py utils.py custom_components\iaqualink\
New-Item -ItemType File custom_components\iaqualink\vendor\__init__.py
```

- [ ] **Step 3: Add HACS release metadata**

Create `hacs.json`:

```json
{
  "name": "Jandy iAqualink",
  "zip_release": true,
  "filename": "ha-iaqualink.zip",
  "homeassistant": "2025.9.3"
}
```

- [ ] **Step 4: Exclude generated build content**

Append to `.gitignore`:

```gitignore
.build/
dist/
.venv/
custom_components/iaqualink/vendor/iaqualink/
custom_components/iaqualink/vendor/_build.py
```

- [ ] **Step 5: Define the pinned integration test environment**

Create `pyproject.toml`:

```toml
[project]
name = "ha-iaqualink"
version = "0.1.0"
requires-python = ">=3.13,<3.14"
dependencies = []

[dependency-groups]
test = [
  "pytest-homeassistant-custom-component==0.13.280",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
```

Run:

```powershell
uv lock
uv sync --group test
```

Expected: the environment resolves Home Assistant 2025.9.3 on Python 3.13.

- [ ] **Step 6: Remove the global library requirement**

Set the relevant fields in `custom_components/iaqualink/manifest.json`:

```json
{
  "domain": "iaqualink",
  "name": "Jandy iAqualink",
  "version": "0.1.0",
  "requirements": ["httpx-ws==0.9.0"]
}
```

Preserve the existing code owners, config flow, documentation, IoT class, logger, and single-entry fields. Remove the Git-based `iaqualink` requirement and the direct `h2` pin.

- [ ] **Step 7: Validate the repository layout**

Run:

```powershell
git status --short
Get-ChildItem custom_components\iaqualink
```

Expected: component files are under `custom_components/iaqualink`, `hacs.json` is at the repository root, and generated library files are absent.

- [ ] **Step 8: Commit the HACS layout**

```powershell
git add .gitignore hacs.json pyproject.toml uv.lock custom_components
git commit -m "build: adopt HACS repository layout"
```

---

### Task 4: Add immutable library lock and vendoring tools

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Create: `library-lock.json`
- Create: `scripts/update_library_lock.py`
- Create: `scripts/vendor_library.py`
- Create: `tests/test_vendor_library.py`

- [ ] **Step 1: Write failing vendoring tests**

Create `tests/test_vendor_library.py`:

```python
from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from scripts.vendor_library import VendorError, vendor_library


def write_lock(path: Path, *, commit: str, tree: str) -> None:
    path.write_text(
        json.dumps(
            {
                "repository": "https://github.com/flz/iaqualink-py.git",
                "ref": "v0.8.0",
                "version": "0.8.0",
                "commit": commit,
                "tree": tree,
            }
        ),
        encoding="utf-8",
    )


@pytest.fixture
def library_checkout(tmp_path: Path) -> Path:
    checkout = tmp_path / "iaqualink-py"
    package = checkout / "src" / "iaqualink"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "client.py").write_text(
        "from .device import AqualinkDevice\n", encoding="utf-8"
    )
    (package / "device.py").write_text(
        "class AqualinkDevice:\n    pass\n", encoding="utf-8"
    )
    (checkout / "LICENSE").write_text("BSD-3-Clause\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=checkout, check=True)
    subprocess.run(["git", "config", "user.name", "Tests"], cwd=checkout, check=True)
    subprocess.run(
        ["git", "config", "user.email", "tests@example.invalid"],
        cwd=checkout,
        check=True,
    )
    subprocess.run(["git", "add", "."], cwd=checkout, check=True)
    subprocess.run(["git", "commit", "-m", "fixture"], cwd=checkout, check=True)
    subprocess.run(["git", "tag", "v0.8.0"], cwd=checkout, check=True)
    return checkout


@pytest.fixture
def library_git_ids(library_checkout: Path) -> tuple[str, str]:
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", *args], cwd=library_checkout, text=True
        ).strip()

    return git("rev-parse", "HEAD"), git("rev-parse", "HEAD:src/iaqualink")


def test_vendor_library_rejects_wrong_commit(
    tmp_path: Path, library_checkout: Path
) -> None:
    lock = tmp_path / "library-lock.json"
    write_lock(lock, commit="0" * 40, tree="0" * 40)

    with pytest.raises(VendorError, match="commit"):
        vendor_library(library_checkout, tmp_path / "vendor", lock)


def test_vendor_library_copies_package_and_metadata(
    tmp_path: Path, library_checkout: Path, library_git_ids: tuple[str, str]
) -> None:
    commit, tree = library_git_ids
    lock = tmp_path / "library-lock.json"
    write_lock(lock, commit=commit, tree=tree)

    destination = tmp_path / "vendor"
    vendor_library(library_checkout, destination, lock)

    assert (destination / "iaqualink" / "client.py").is_file()
    metadata = (destination / "_build.py").read_text(encoding="utf-8")
    assert 'LIBRARY_VERSION = "0.8.0"' in metadata
    assert f'LIBRARY_COMMIT = "{commit}"' in metadata


def test_vendor_library_rejects_version_mismatch(
    tmp_path: Path, library_checkout: Path, library_git_ids: tuple[str, str]
) -> None:
    commit, tree = library_git_ids
    lock = tmp_path / "library-lock.json"
    write_lock(lock, commit=commit, tree=tree)
    payload = json.loads(lock.read_text(encoding="utf-8"))
    payload["version"] = "0.8.1"
    lock.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(VendorError, match="version"):
        vendor_library(library_checkout, tmp_path / "vendor", lock)
```

Add rejection tests for a dirty tracked checkout and an absolute internal
import:

```python
def test_vendor_library_rejects_dirty_checkout(
    tmp_path: Path, library_checkout: Path, library_git_ids: tuple[str, str]
) -> None:
    commit, tree = library_git_ids
    lock = tmp_path / "library-lock.json"
    write_lock(lock, commit=commit, tree=tree)
    (library_checkout / "src" / "iaqualink" / "client.py").write_text(
        "changed = True\n", encoding="utf-8"
    )

    with pytest.raises(VendorError, match="dirty"):
        vendor_library(library_checkout, tmp_path / "vendor", lock)


def test_vendor_library_rejects_absolute_internal_import(
    tmp_path: Path, library_checkout: Path
) -> None:
    client = library_checkout / "src" / "iaqualink" / "client.py"
    client.write_text(
        "from iaqualink.device import AqualinkDevice\n", encoding="utf-8"
    )
    subprocess.run(["git", "add", "."], cwd=library_checkout, check=True)
    subprocess.run(
        ["git", "commit", "-m", "absolute import"],
        cwd=library_checkout,
        check=True,
    )
    subprocess.run(
        ["git", "tag", "--force", "v0.8.0"], cwd=library_checkout, check=True
    )
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=library_checkout, text=True
    ).strip()
    tree = subprocess.check_output(
        ["git", "rev-parse", "HEAD:src/iaqualink"],
        cwd=library_checkout,
        text=True,
    ).strip()
    lock = tmp_path / "library-lock.json"
    write_lock(lock, commit=commit, tree=tree)

    with pytest.raises(VendorError, match="absolute internal import"):
        vendor_library(library_checkout, tmp_path / "vendor", lock)
```

- [ ] **Step 2: Run the tests and verify the tool is missing**

Run:

```powershell
pytest tests/test_vendor_library.py -q
```

Expected: collection fails because `scripts.vendor_library` does not exist.

- [ ] **Step 3: Implement the vendoring tool**

Create `scripts/vendor_library.py` with:

```python
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path
import shutil
import subprocess


class VendorError(RuntimeError):
    pass


def git(source: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=source, text=True
    ).strip()


def vendor_library(source: Path, destination: Path, lock_path: Path) -> None:
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    commit = git(source, "rev-parse", "HEAD")
    tree = git(source, "rev-parse", "HEAD:src/iaqualink")
    if git(source, "status", "--porcelain", "--untracked-files=no"):
        raise VendorError("library checkout is dirty")
    if commit != lock["commit"]:
        raise VendorError(f"library commit {commit} does not match lock")
    if tree != lock["tree"]:
        raise VendorError(f"library tree {tree} does not match lock")
    tag = git(source, "describe", "--tags", "--exact-match", commit)
    if tag != lock["ref"] or tag.removeprefix("v") != lock["version"]:
        raise VendorError(f"library version {tag} does not match lock")

    for path in (source / "src" / "iaqualink").rglob("*.py"):
        parsed = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(parsed):
            if isinstance(node, ast.ImportFrom):
                imports = [node.module or ""]
            elif isinstance(node, ast.Import):
                imports = [alias.name for alias in node.names]
            else:
                imports = []
            if any(
                imported == "iaqualink" or imported.startswith("iaqualink.")
                for imported in imports
            ):
                raise VendorError(f"absolute internal import in {path}")

    package_destination = destination / "iaqualink"
    shutil.rmtree(package_destination, ignore_errors=True)
    destination.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source / "src" / "iaqualink", package_destination)
    shutil.copy2(source / "LICENSE", destination / "IAQUALINK_LICENSE")
    (destination / "_build.py").write_text(
        (
            f'LIBRARY_VERSION = "{lock["version"]}"\n'
            f'LIBRARY_COMMIT = "{commit}"\n'
        ),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--lock", type=Path, required=True)
    args = parser.parse_args()
    vendor_library(args.source, args.destination, args.lock)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Implement lock generation**

Create `scripts/update_library_lock.py`:

```python
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess


def git(source: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=source, text=True
    ).strip()


def update_lock(
    source: Path, ref: str, version: str, output: Path
) -> None:
    commit = git(source, "rev-parse", f"{ref}^{{commit}}")
    tree = git(source, "rev-parse", f"{ref}^{{commit}}:src/iaqualink")
    exact_tag = git(source, "describe", "--tags", "--exact-match", commit)
    if exact_tag != ref or exact_tag.removeprefix("v") != version:
        raise ValueError(f"{ref} does not identify library version {version}")
    payload = {
        "repository": "https://github.com/flz/iaqualink-py.git",
        "ref": ref,
        "version": version,
        "commit": commit,
        "tree": tree,
    }
    output.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--ref", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    update_lock(args.source, args.ref, args.version, args.output)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Generate the real lock from the library release**

Run:

```powershell
git clone https://github.com/flz/iaqualink-py.git .build\iaqualink-py
git -C .build\iaqualink-py checkout v0.8.0
python scripts\update_library_lock.py `
  --source .build\iaqualink-py `
  --ref v0.8.0 `
  --version 0.8.0 `
  --output library-lock.json
```

Expected: the lock contains the immutable commit and tree object IDs resolved from `v0.8.0`.

- [ ] **Step 6: Run vendoring tests**

Run:

```powershell
pytest tests/test_vendor_library.py -q
```

Expected: all tests pass.

- [ ] **Step 7: Commit lock tooling**

```powershell
git add library-lock.json scripts tests/test_vendor_library.py
git commit -m "build: vendor locked iaqualink source"
```

---

### Task 5: Migrate the integration to the vendored library API

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Create: `custom_components/iaqualink/coordinator.py`
- Modify: `custom_components/iaqualink/__init__.py`
- Modify: `custom_components/iaqualink/entity.py`
- Modify: `custom_components/iaqualink/{binary_sensor,climate,sensor,switch}.py`
- Create: `tests/test_coordinator.py`

- [ ] **Step 1: Generate the vendored source for local tests**

Run:

```powershell
python scripts\vendor_library.py `
  --source .build\iaqualink-py `
  --destination custom_components\iaqualink\vendor `
  --lock library-lock.json
```

- [ ] **Step 2: Write the failing coordinator refresh test**

Create `tests/test_coordinator.py` with a mocked supported system:

```python
async def test_coordinator_refreshes_all_supported_systems(
    hass, config_entry, mock_system
) -> None:
    coordinator = AqualinkDataUpdateCoordinator(
        hass,
        config_entry=config_entry,
        systems={mock_system.serial: mock_system},
    )

    await coordinator.async_refresh()

    mock_system.refresh.assert_awaited_once_with()
    assert coordinator.last_update_success is True
```

Add a service-error test:

```python
async def test_coordinator_converts_service_error_to_update_failed(
    hass, config_entry, mock_system
) -> None:
    mock_system.refresh.side_effect = AqualinkServiceException("unavailable")
    coordinator = AqualinkDataUpdateCoordinator(
        hass,
        config_entry=config_entry,
        systems={mock_system.serial: mock_system},
    )

    await coordinator.async_refresh()

    assert coordinator.last_update_success is False
```

- [ ] **Step 3: Implement the coordinator**

Create `custom_components/iaqualink/coordinator.py`:

```python
from __future__ import annotations

from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import DOMAIN
from .vendor.iaqualink.exception import AqualinkServiceException
from .vendor.iaqualink.system import AqualinkSystem


class AqualinkDataUpdateCoordinator(
    DataUpdateCoordinator[dict[str, AqualinkSystem]]
):
    def __init__(
        self,
        hass: HomeAssistant,
        *,
        config_entry: ConfigEntry,
        systems: dict[str, AqualinkSystem],
    ) -> None:
        super().__init__(
            hass,
            logger=__import__("logging").getLogger(__name__),
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=timedelta(seconds=15),
        )
        self.systems = systems

    async def _async_update_data(self) -> dict[str, AqualinkSystem]:
        try:
            for system in self.systems.values():
                if system.supported:
                    await system.refresh()
        except AqualinkServiceException as err:
            raise UpdateFailed(str(err) or type(err).__name__) from err
        return self.systems
```

Use a normal module-level logger in the final implementation rather than the
inline `__import__` expression:

```python
LOGGER = logging.getLogger(__name__)
```

- [ ] **Step 4: Replace direct global imports and timer setup**

In `custom_components/iaqualink/__init__.py`:

```python
from .coordinator import AqualinkDataUpdateCoordinator
from .vendor.iaqualink.client import AqualinkClient
from .vendor.iaqualink.device import (
    AqualinkBinarySensor,
    AqualinkClimate,
    AqualinkLight,
    AqualinkSensor,
    AqualinkSwitch,
)
from .vendor.iaqualink.exception import AqualinkServiceException
```

Replace calls to `system.update()` and `system.online` with coordinator-driven
`system.refresh()` and `system.status`. Remove `async_track_time_interval` and
the custom dispatcher. Store the client, systems, coordinator, and categorized
devices in `entry.runtime_data`, call:

```python
await coordinator.async_config_entry_first_refresh()
await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
```

Register `coordinator.async_shutdown` and `client.close` through config-entry
unload handling.

- [ ] **Step 5: Convert the base entity to `CoordinatorEntity`**

In `custom_components/iaqualink/entity.py`, inherit from:

```python
class AqualinkEntity(
    CoordinatorEntity[AqualinkDataUpdateCoordinator], Entity
):
```

Initialize with the coordinator and device. Set availability from:

```python
return self.coordinator.last_update_success and self.dev.system.status in {
    SystemStatus.CONNECTED,
    SystemStatus.ONLINE,
}
```

Remove dispatcher registration and `assumed_state` logic based on the removed
`online` property.

- [ ] **Step 6: Update platform imports and entity constructors**

All platforms import device types through `.vendor.iaqualink.device`.
Constructors receive the coordinator:

```python
HassAqualinkSwitch(config_entry.runtime_data.coordinator, dev)
```

Use the current device API:

```python
self.dev.value
self.dev.is_on
await self.dev.turn_on()
await self.dev.turn_off()
```

Climate adapters use `AqualinkClimate` properties rather than private heater
state from the old `AqualinkThermostat`.

- [ ] **Step 7: Run coordinator and platform tests**

Run:

```powershell
pytest tests/test_coordinator.py tests/test_init.py `
  tests/test_binary_sensor.py tests/test_climate.py `
  tests/test_sensor.py tests/test_switch.py -q
```

Expected: all selected tests pass and no test imports global `iaqualink`.

- [ ] **Step 8: Commit the API migration**

```powershell
git add custom_components tests
git commit -m "refactor: use vendored coordinator API"
```

---

### Task 6: Implement and test ICL light entities

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Modify: `custom_components/iaqualink/light.py`
- Create: `tests/test_light.py`
- Create: `tests/fixtures/iaqua_icl_devices.json`

- [ ] **Step 1: Add an ICL discovery fixture**

Create `tests/fixtures/iaqua_icl_devices.json` containing the captured,
credential-free wire fields:

```json
{
  "devices_screen": [
    {"status": "Online"},
    {"response": ""},
    {"group": "1"}
  ],
  "icl_info_list": [
    {
      "zoneId": 1,
      "zoneName": "Pool lights",
      "zoneStatus": "off",
      "zoneColor": "0",
      "zoneColorVal": "off",
      "dim_level": "100",
      "red_val": "0",
      "green_val": "255",
      "blue_val": "221",
      "white_val": "137"
    }
  ]
}
```

- [ ] **Step 2: Write failing entity capability tests**

Create `tests/test_light.py`:

```python
def test_icl_light_exposes_rgbw_brightness_and_effects(
    icl_light_entity,
) -> None:
    assert icl_light_entity.supported_color_modes == {ColorMode.RGBW}
    assert icl_light_entity.rgbw_color == (0, 255, 221, 137)
    assert icl_light_entity.brightness == 255
    assert "Emerald Green" in icl_light_entity.effect_list
```

Add command-routing tests:

```python
async def test_icl_rgbw_command(icl_light_entity, icl_device) -> None:
    await icl_light_entity.async_turn_on(rgbw_color=(10, 20, 30, 40))
    icl_device.set_rgbw.assert_awaited_once_with(10, 20, 30, 40)


async def test_icl_brightness_command(icl_light_entity, icl_device) -> None:
    await icl_light_entity.async_turn_on(brightness=128)
    icl_device.set_brightness_percentage.assert_awaited_once_with(50)


async def test_icl_effect_command(icl_light_entity, icl_device) -> None:
    await icl_light_entity.async_turn_on(effect="Emerald Green")
    icl_device.set_effect.assert_awaited_once_with("Emerald Green")
```

- [ ] **Step 3: Run the tests and verify the old adapter fails**

Run:

```powershell
pytest tests/test_light.py -q
```

Expected: failures because the old adapter uses
`supports_rgb_color`/`set_rgb_color` instead of
`supports_rgbw`/`set_rgbw`.

- [ ] **Step 4: Implement current light capabilities**

Use:

```python
if dev.supports_rgbw:
    self._attr_color_mode = ColorMode.RGBW
    self._attr_supported_color_modes = {ColorMode.RGBW}
elif dev.supports_brightness:
    self._attr_color_mode = ColorMode.BRIGHTNESS
    self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
else:
    self._attr_color_mode = ColorMode.ONOFF
    self._attr_supported_color_modes = {ColorMode.ONOFF}

if dev.supports_effect:
    self._attr_effect_list = dev.effect_list
    self._attr_supported_features = LightEntityFeature.EFFECT
```

Map state with:

```python
@property
def rgbw_color(self) -> tuple[int, int, int, int] | None:
    return self.dev.rgbw


@property
def brightness(self) -> int | None:
    value = self.dev.brightness_percentage
    return None if value is None else round(value * 255 / 100)
```

Route one command per call, in this order:

```python
if rgbw := kwargs.get(ATTR_RGBW_COLOR):
    await self.dev.set_rgbw(*rgbw)
elif effect := kwargs.get(ATTR_EFFECT):
    await self.dev.set_effect(effect)
elif brightness := kwargs.get(ATTR_BRIGHTNESS):
    await self.dev.set_brightness_percentage(round(brightness * 100 / 255 / 5) * 5)
else:
    await self.dev.turn_on()
await self.coordinator.async_request_refresh()
```

Cancel any existing debounce task during entity removal and preserve a strong
reference to every created task.

- [ ] **Step 5: Test ICL discovery from the wire fixture**

Parse `tests/fixtures/iaqua_icl_devices.json` through the vendored
`IaquaSystem._parse_devices_response()` and assert:

```python
assert "icl_zone_1" in system.devices
assert system.devices["icl_zone_1"].label == "Pool lights"
```

- [ ] **Step 6: Run all light tests**

Run:

```powershell
pytest tests/test_light.py -q
```

Expected: all light discovery, state, and command tests pass.

- [ ] **Step 7: Commit ICL Home Assistant support**

```powershell
git add custom_components/iaqualink/light.py tests
git commit -m "feat: add ICL light entities"
```

---

### Task 7: Add safe diagnostics

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Create: `custom_components/iaqualink/diagnostics.py`
- Modify: `custom_components/iaqualink/vendor/__init__.py`
- Create: `tests/test_diagnostics.py`

- [ ] **Step 1: Write the failing diagnostics test**

```python
async def test_diagnostics_report_component_and_library_builds(
    hass, config_entry
) -> None:
    result = await async_get_config_entry_diagnostics(hass, config_entry)

    assert result == {
        "integration_version": "0.1.0",
        "library_version": "0.8.0",
        "library_commit": config_entry.runtime_data.library_commit,
        "systems": [{"type": "iaqua", "status": "ONLINE"}],
    }
    serialized = json.dumps(result)
    assert "password" not in serialized
    assert "token" not in serialized
    assert "session" not in serialized
```

- [ ] **Step 2: Implement diagnostics using generated metadata**

Create `custom_components/iaqualink/diagnostics.py`:

```python
from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import AqualinkConfigEntry
from .manifest import INTEGRATION_VERSION
from .vendor._build import LIBRARY_COMMIT, LIBRARY_VERSION

TO_REDACT = {"username", "password", "token", "session_id", "serial"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: AqualinkConfigEntry
) -> dict:
    data = {
        "integration_version": INTEGRATION_VERSION,
        "library_version": LIBRARY_VERSION,
        "library_commit": LIBRARY_COMMIT,
        "systems": [
            {"type": system.type, "status": system.status.name}
            for system in entry.runtime_data.systems.values()
        ],
    }
    return async_redact_data(data, TO_REDACT)
```

Read the integration version from `manifest.json` through one focused helper;
do not duplicate it as a manually maintained constant.

- [ ] **Step 3: Run diagnostics tests**

Run:

```powershell
pytest tests/test_diagnostics.py -q
```

Expected: all diagnostics tests pass with no sensitive values.

- [ ] **Step 4: Commit diagnostics**

```powershell
git add custom_components/iaqualink/diagnostics.py tests/test_diagnostics.py
git commit -m "feat: add build diagnostics"
```

---

### Task 8: Build and validate the HACS release artifact

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Create: `scripts/build_release.py`
- Create: `tests/test_release_archive.py`
- Create: `.github/workflows/validate.yml`
- Create: `.github/workflows/release.yml`

- [ ] **Step 1: Write a failing archive-content test**

```python
from pathlib import Path
import zipfile

import pytest

from scripts.build_release import build_release


@pytest.fixture(scope="module")
def library_checkout() -> Path:
    checkout = Path(".build/iaqualink-py")
    assert checkout.is_dir()
    return checkout


@pytest.fixture
def built_archive(library_checkout: Path) -> Path:
    build_release(library_checkout)
    return Path("dist/ha-iaqualink.zip")


def test_release_archive_contains_component_and_vendor(
    built_archive: Path,
) -> None:
    with zipfile.ZipFile(built_archive) as archive:
        names = set(archive.namelist())

    assert "custom_components/iaqualink/manifest.json" in names
    assert "custom_components/iaqualink/vendor/iaqualink/client.py" in names
    assert "custom_components/iaqualink/vendor/_build.py" in names
    assert not any(name.startswith(".git/") for name in names)


def test_release_archive_is_reproducible(
    built_archive: Path, library_checkout: Path
) -> None:
    first_build = built_archive.read_bytes()

    build_release(library_checkout)

    assert built_archive.read_bytes() == first_build
```

- [ ] **Step 2: Implement deterministic archive creation**

`scripts/build_release.py` must:

1. Copy the tracked `custom_components/iaqualink` tree into `.build/`.
2. Run `vendor_library()` into the copied `vendor/` directory.
3. Compile every Python file with `python -m compileall`.
4. Write `dist/ha-iaqualink.zip` with paths rooted at `custom_components/`.
5. Sort archive entries and normalize timestamps for reproducibility.

Use:

```python
archive_path = Path("dist/ha-iaqualink.zip")
archive_path.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(component_root.rglob("*")):
        if path.is_file():
            info = zipfile.ZipInfo(
                path.relative_to(build_root).as_posix(),
                date_time=(1980, 1, 1, 0, 0, 0),
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
```

- [ ] **Step 3: Add the validation workflow**

Create `.github/workflows/validate.yml`:

```yaml
name: Validate

on:
  pull_request:
  push:
    branches: [main]

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - name: Read library lock
        id: lock
        run: |
          echo "repository=$(jq -r .repository library-lock.json)" >> "$GITHUB_OUTPUT"
          echo "commit=$(jq -r .commit library-lock.json)" >> "$GITHUB_OUTPUT"
      - uses: actions/checkout@v7
        with:
          repository: flz/iaqualink-py
          ref: ${{ steps.lock.outputs.commit }}
          path: .build/iaqualink-py
      - uses: astral-sh/setup-uv@v7
        with:
          python-version: "3.13"
      - run: uv sync --group test
      - run: uv run python scripts/build_release.py --library .build/iaqualink-py
      - run: uv run pytest
      - run: uv run python -m compileall .build/custom_components
```

- [ ] **Step 4: Add release publication**

Create `.github/workflows/release.yml`:

```yaml
name: Release

on:
  push:
    tags: ["v*"]

permissions:
  contents: write

jobs:
  release:
    runs-on: ubuntu-latest
    steps:
      - name: Check out integration
        uses: actions/checkout@v7
      - name: Read library lock
        id: lock
        run: |
          echo "repository=$(jq -r .repository library-lock.json)" >> "$GITHUB_OUTPUT"
          echo "commit=$(jq -r .commit library-lock.json)" >> "$GITHUB_OUTPUT"
      - name: Check out locked library
        uses: actions/checkout@v7
        with:
          repository: flz/iaqualink-py
          ref: ${{ steps.lock.outputs.commit }}
          path: .build/iaqualink-py
      - uses: astral-sh/setup-uv@v7
        with:
          python-version: "3.13"
      - run: uv sync --group test
      - run: uv run python scripts/build_release.py --library .build/iaqualink-py
      - run: uv run pytest
      - run: uv run python -m compileall .build/custom_components
      - run: gh release create "${GITHUB_REF_NAME}" dist/ha-iaqualink.zip --generate-notes
        env:
          GH_TOKEN: ${{ github.token }}
```

Keep build and publication in this one job so `dist/ha-iaqualink.zip` is the
exact tested artifact and never relies on files crossing job boundaries.

- [ ] **Step 5: Run local release validation**

Run:

```powershell
python scripts\build_release.py --library .build\iaqualink-py
pytest -q
python -m zipfile -l dist\ha-iaqualink.zip
```

Expected: tests pass and the archive includes the component plus vendored
library under `custom_components/iaqualink`.

- [ ] **Step 6: Commit release automation**

```powershell
git add scripts tests .github
git commit -m "build: publish self-contained HACS releases"
```

---

### Task 9: Release, deploy, verify, and document rollback

**Repository:** `matiazo/ha-iaqualink`

**Files:**
- Modify: `README.md`
- Release: `v0.1.0`
- Deploy: HACS on `dell7050`

- [ ] **Step 1: Document HACS installation and controlled versions**

Add to `README.md`:

```markdown
## Installation

1. Add `https://github.com/matiazo/ha-iaqualink` to HACS as a custom
   Integration repository.
2. Install **Jandy iAqualink**.
3. Restart Home Assistant.
4. Add or reload the iAqualink config entry.

Each integration release includes the exact `iaqualink-py` revision shown in
Home Assistant diagnostics. No global `iaqualink` package is used.

## Rollback

In HACS, open Jandy iAqualink, select **Redownload**, choose the previous
release, and restart Home Assistant. The component and vendored library roll
back together.
```

- [ ] **Step 2: Run the complete integration validation**

Run:

```powershell
python scripts\build_release.py --library .build\iaqualink-py
pytest
python -m compileall .build\custom_components
```

Expected: all commands exit zero.

- [ ] **Step 3: Commit documentation**

```powershell
git add README.md
git commit -m "docs: add HACS installation and rollback"
```

- [ ] **Step 4: Create the first integration release**

After the integration PR is merged and CI is green:

```powershell
git switch main
git pull --ff-only
git tag -a v0.1.0 -m "ha-iaqualink 0.1.0"
git push origin v0.1.0
```

Expected: GitHub release `v0.1.0` contains `ha-iaqualink.zip`.

- [ ] **Step 5: Install through HACS**

Add `https://github.com/matiazo/ha-iaqualink` as a custom HACS integration
repository, install `v0.1.0`, and restart Home Assistant. Do not run `pip
install` in the container.

- [ ] **Step 6: Verify the loaded build**

Download integration diagnostics and confirm:

```text
integration_version: 0.1.0
library_version: 0.8.0
library_commit: the 40-character commit printed by the command below
```

The commit value is generated from the lock and must exactly match:

```powershell
Get-Content library-lock.json | ConvertFrom-Json | Select-Object commit
```

- [ ] **Step 7: Verify read-only ICL discovery**

Reload the config entry and confirm:

```text
Entity: light.pool_lights
Color mode: rgbw
Brightness: available
Effects: available
```

Check the Home Assistant log for one successful refresh and no import from
`/usr/local/lib/python*/site-packages/iaqualink`.

- [ ] **Step 8: Test one physical command**

With the pool area observed and safe, turn `light.pool_lights` on, select one
preset color, then turn it off. Confirm the physical light and Home Assistant
state agree after the next coordinator refresh.

- [ ] **Step 9: Verify rollback**

Use HACS **Redownload** to select the previous custom integration release,
restart Home Assistant, and confirm diagnostics show the previous paired
component/library versions. Reinstall `v0.1.0` after the rollback test.
