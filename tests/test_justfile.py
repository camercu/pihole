"""Recipes hand operator arguments to Ansible as typed."""

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def test_deploy_keeps_a_quoted_argument_whole(tmp_path):
    # GIVEN an ansible-playbook stand-in that prints each argument in brackets,
    # and no keychain token, so the wrapper runs it as-is
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ansible-playbook"
    fake.write_text('#!/bin/sh\nfor a in "$@"; do printf "[%s]" "$a"; done\n')
    fake.chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}",
           "PIHOLE_OP_TOKEN_SERVICE": "no-such-entry"}
    # WHEN deploy runs with a quoted extra var holding a space
    result = subprocess.run(["just", "deploy", "--check", "-e", "a=1 b=2"],
                            cwd=REPO, env=env, capture_output=True, text=True)
    # THEN ansible-playbook gets it as one argument
    assert result.stdout == "[site.yml][--check][-e][a=1 b=2]", result.stderr
