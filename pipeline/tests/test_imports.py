import importlib
import pkgutil

import watchtower


def test_every_module_imports():
    """A syntax error anywhere in the package fails CI, not a later run."""
    for m in pkgutil.walk_packages(watchtower.__path__, "watchtower."):
        importlib.import_module(m.name)
