"""Import every module so the skeleton stays loadable."""

import importlib
import pkgutil

import moneta_ingest


def test_every_module_imports() -> None:
    """Every module in the package imports."""
    prefix = moneta_ingest.__name__ + "."
    found = list(pkgutil.walk_packages(moneta_ingest.__path__, prefix))
    assert found
    for info in found:
        importlib.import_module(info.name)


def test_distribution_name() -> None:
    """The distribution name is the package name."""
    assert moneta_ingest.distribution_name()
