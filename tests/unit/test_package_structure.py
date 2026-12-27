"""Every module in the package must import cleanly and document its responsibility.

This keeps the (large) skeleton honest: a syntax error or a missing docstring in any planned
module is caught immediately, long before the module is implemented.
"""

from __future__ import annotations

import ast
import importlib
import importlib.util
import pkgutil
from pathlib import Path

import pytest

import finsight

pytestmark = pytest.mark.unit


def _all_modules() -> list[str]:
    return [m.name for m in pkgutil.walk_packages(finsight.__path__, prefix="finsight.")]


def test_there_are_many_modules() -> None:
    assert len(_all_modules()) > 60


@pytest.mark.parametrize("name", _all_modules())
def test_module_imports_and_has_docstring(name: str) -> None:
    if name.startswith("finsight.ui.") or name == "finsight.cli":
        # These need optional packages, so read them instead; test_ui_* and test_cli import them.
        spec = importlib.util.find_spec("finsight")
        assert spec is not None and spec.origin is not None
        path = Path(spec.origin).parent.joinpath(*name.split(".")[1:])
        source = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
        doc = ast.get_docstring(ast.parse(source.read_text(encoding="utf-8")))
    else:
        doc = importlib.import_module(name).__doc__
    assert doc and doc.strip(), f"{name} needs a module docstring"
