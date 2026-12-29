#!/bin/sh
# Build, venv and toolchain trees are pruned; skills dirs and the real stale copies beside them are still reported.
exec pytest -q tests/test_doctor.py -k 'build_and_venv_trees or named_like_a_build_tree'
