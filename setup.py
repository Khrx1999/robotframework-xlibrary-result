# -*- coding: utf-8 -*-
"""
setup.py — minimal shim for backwards compatibility.

All package metadata lives in ``pyproject.toml`` (PEP 621). This file exists
only so legacy commands like ``python setup.py sdist bdist_wheel`` continue
to work. For modern builds, prefer::

    python -m build
"""
from setuptools import setup

if __name__ == "__main__":
    setup()
