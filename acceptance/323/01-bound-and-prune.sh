#!/bin/sh
# The scan stops below depth 11 and prunes .local, site-packages, toolchain, app and media dirs; real copies are still reported.
exec pytest -q tests/test_doctor.py -k 'below_depth_11 or app_and_media_folders or build_and_venv_trees or linked_worktrees'
