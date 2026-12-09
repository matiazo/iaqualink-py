"""Tests verifying that iaqualink is relocatable (no absolute self-imports)."""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

_SRC_ROOT = Path(__file__).parent.parent / "src" / "iaqualink"


# ---------------------------------------------------------------------------
# Static AST test
# ---------------------------------------------------------------------------


def _collect_absolute_iaqualink_imports(
    root: Path,
) -> list[tuple[Path, int, str]]:
    """Return (file, lineno, stmt) for every top-level absolute iaqualink import."""
    violations: list[tuple[Path, int, str]] = []
    for py_file in sorted(root.rglob("*.py")):
        source = py_file.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                # level > 0 means it's already relative — skip
                if (
                    node.level == 0
                    and node.module
                    and (
                        node.module == "iaqualink"
                        or node.module.startswith("iaqualink.")
                    )
                ):
                    stmt = ast.unparse(node)
                    violations.append(
                        (
                            py_file.relative_to(root.parent.parent),
                            node.lineno,
                            stmt,
                        )
                    )
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "iaqualink" or alias.name.startswith(
                        "iaqualink."
                    ):
                        stmt = ast.unparse(node)
                        violations.append(
                            (
                                py_file.relative_to(root.parent.parent),
                                node.lineno,
                                stmt,
                            )
                        )
            elif isinstance(node, ast.Call):
                # Reject importlib.import_module("iaqualink...") absolute strings
                func = node.func
                is_import_module = (
                    isinstance(func, ast.Attribute)
                    and func.attr == "import_module"
                ) or (isinstance(func, ast.Name) and func.id == "import_module")
                if is_import_module and node.args:
                    first_arg = node.args[0]
                    if isinstance(first_arg, ast.Constant) and isinstance(
                        first_arg.value, str
                    ):
                        val = first_arg.value
                        if val == "iaqualink" or val.startswith("iaqualink."):
                            stmt = ast.unparse(node)
                            violations.append(
                                (
                                    py_file.relative_to(root.parent.parent),
                                    node.lineno,
                                    stmt,
                                )
                            )
    return violations


def test_no_absolute_iaqualink_imports() -> None:
    """No src/iaqualink module may use an absolute 'from iaqualink…' import."""
    violations = _collect_absolute_iaqualink_imports(_SRC_ROOT)
    if violations:
        lines = [f"  {f}:{ln}: {stmt}" for f, ln, stmt in violations]
        pytest.fail(
            "Absolute self-imports found in src/iaqualink:\n" + "\n".join(lines)
        )


# ---------------------------------------------------------------------------
# Dynamic relocation test
# ---------------------------------------------------------------------------


def test_relocatable_under_vendor_namespace(tmp_path: Path) -> None:
    """Copy src/iaqualink into a nested vendor namespace and confirm importable."""
    # Build  tmp_path/custom_components/iaqualink/vendor/iaqualink/
    vendor_root = (
        tmp_path / "custom_components" / "iaqualink" / "vendor" / "iaqualink"
    )
    vendor_root.mkdir(parents=True)

    # Copy source tree
    shutil.copytree(_SRC_ROOT, vendor_root, dirs_exist_ok=True)

    # Create __init__.py stubs for each intermediate package
    for pkg_dir in [
        tmp_path / "custom_components",
        tmp_path / "custom_components" / "iaqualink",
        tmp_path / "custom_components" / "iaqualink" / "vendor",
    ]:
        init = pkg_dir / "__init__.py"
        if not init.exists():
            init.write_text("", encoding="utf-8")

    # Script that imports AqualinkClient through the nested namespace
    script = textwrap.dedent(
        """\
        import sys
        sys.path.insert(0, sys.argv[1])
        from custom_components.iaqualink.vendor.iaqualink import AqualinkClient
        from custom_components.iaqualink.vendor.iaqualink.utils import (  # noqa: F401
            robots,
            websockets,
        )
        from custom_components.iaqualink.vendor.iaqualink.cli import app  # noqa: F401
        assert "iaqualink" not in sys.modules, "absolute iaqualink imported"
        print(AqualinkClient.__name__)
        """
    )

    result = subprocess.run(
        [sys.executable, "-c", script, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, (
        f"Subprocess failed:\nstdout: {result.stdout}\nstderr: {result.stderr}"
    )
    assert "AqualinkClient" in result.stdout, (
        f"Expected 'AqualinkClient' in stdout, got: {result.stdout!r}"
    )
