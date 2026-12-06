"""Import every module so the skeleton stays loadable."""

import importlib
import pkgutil

import moneta_contracts


def test_every_module_imports() -> None:
    """Every module in the package imports."""
    prefix = moneta_contracts.__name__ + "."
    found = list(pkgutil.walk_packages(moneta_contracts.__path__, prefix))
    assert found
    for info in found:
        importlib.import_module(info.name)


def test_distribution_name() -> None:
    assert moneta_contracts.distribution_name()
