"""The deploy-key wrapper gives one command a private agent holding only the
Pi's deploy key, or runs it as-is when no 1Password token is set up."""

import os
import subprocess
import time
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "with-deploy-key.sh"


def wrapper_env(tmp_path, token="ops_token"):
    """Env whose security prints token (none: no keychain entry) and whose op
    prints a fresh key; returns (env, key fingerprint)."""
    key = tmp_path / "deploy"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
    fingerprint = subprocess.run(
        ["ssh-keygen", "-l", "-f", key], check=True, capture_output=True, text=True
    ).stdout.split()[1]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    security = f"echo {token}" if token else "exit 44"
    (bin_dir / "security").write_text(f"#!/bin/sh\n{security}\n")
    (bin_dir / "op").write_text(f"#!/bin/sh\ncat {key}\n")
    for tool in ("security", "op"):
        (bin_dir / tool).chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if k not in ("SSH_AUTH_SOCK", "SSH_AGENT_PID", "ANSIBLE_SSH_COMMON_ARGS")}
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["ANSIBLE_VAULT_PASSWORD_FILE"] = str(tmp_path / "vault-pass")
    return env, fingerprint


def test_command_sees_only_the_deploy_key(tmp_path):
    # GIVEN a keychain token, and 1Password holding the deploy key
    env, fingerprint = wrapper_env(tmp_path)
    # WHEN a command runs under the wrapper
    result = subprocess.run([SCRIPT, "ssh-add", "-l"], env=env, capture_output=True, text=True)
    # THEN its agent lists the deploy key and nothing else
    assert [line.split()[1] for line in result.stdout.splitlines()] == [fingerprint]


def test_ansible_ssh_uses_the_private_agent(tmp_path):
    # GIVEN a keychain token, and an ~/.ssh/config that may name another agent
    env, _ = wrapper_env(tmp_path)
    # WHEN a command reads the ssh flags Ansible will pass, and its own agent
    result = subprocess.run(
        [SCRIPT, "sh", "-c", 'echo "$ANSIBLE_SSH_COMMON_ARGS|$SSH_AUTH_SOCK"'],
        env=env, capture_output=True, text=True,
    )
    args, sock = result.stdout.strip().split("|")
    # THEN the flags point ssh at that agent, which beats the config
    assert f"-o IdentityAgent={sock}" in args, result.stdout


def test_agent_stops_when_the_command_exits(tmp_path):
    # GIVEN a command that reports its agent's socket
    env, _ = wrapper_env(tmp_path)
    result = subprocess.run(
        [SCRIPT, "sh", "-c", "echo $SSH_AUTH_SOCK"], env=env, capture_output=True, text=True
    )
    sock = Path(result.stdout.strip())
    assert sock.is_absolute(), result.stdout + result.stderr
    # WHEN the wrapper returns THEN that agent is gone, and its socket with it;
    # the agent removes the socket as it exits, so allow it a moment
    deadline = time.monotonic() + 5
    while sock.exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not sock.exists()


def test_failing_command_fails_the_wrapper(tmp_path):
    # GIVEN a command that fails, as a failed deploy does
    env, _ = wrapper_env(tmp_path)
    # WHEN it runs under the wrapper THEN its exit status comes back
    assert subprocess.run([SCRIPT, "sh", "-c", "exit 3"], env=env).returncode == 3


def test_command_does_not_run_without_the_key(tmp_path):
    # GIVEN a token, but op cannot read the deploy key
    env, _ = wrapper_env(tmp_path)
    (Path(env["PATH"].split(":")[0]) / "op").write_text("#!/bin/sh\nexit 1\n")
    marker = tmp_path / "ran"
    # WHEN a command runs under the wrapper
    subprocess.run([SCRIPT, "touch", marker], env=env, capture_output=True)
    # THEN the command never starts
    assert not marker.exists()


def test_without_a_token_the_command_keeps_the_callers_agent(tmp_path):
    # GIVEN no keychain token, and a caller with an agent of their own
    env, _ = wrapper_env(tmp_path, token=None)
    env["SSH_AUTH_SOCK"] = "/caller/agent.sock"
    # WHEN a command runs under the wrapper
    result = subprocess.run([SCRIPT, "sh", "-c", 'echo "$SSH_AUTH_SOCK"'],
                            env=env, capture_output=True, text=True)
    # THEN it runs as-is, with the caller's agent
    assert result.stdout.strip() == "/caller/agent.sock"


def test_ssh_offers_the_agent_key_even_if_the_config_hides_unlisted_keys(tmp_path):
    # GIVEN a keychain token, and an ~/.ssh/config that may set IdentitiesOnly
    env, _ = wrapper_env(tmp_path)
    # WHEN a command reads the ssh flags Ansible will pass
    result = subprocess.run(
        [SCRIPT, "sh", "-c", 'echo "$ANSIBLE_SSH_COMMON_ARGS"'],
        env=env, capture_output=True, text=True,
    )
    # THEN they let ssh offer the agent's key, which no IdentityFile lists
    assert "-o IdentitiesOnly=no" in result.stdout, result.stdout


def test_token_is_found_when_user_is_unset(tmp_path):
    # GIVEN a keychain holding the token under the login name only
    env, fingerprint = wrapper_env(tmp_path)
    account = subprocess.run(["id", "-un"], capture_output=True, text=True,
                             check=True).stdout.strip()
    (tmp_path / "bin" / "security").write_text(
        f'#!/bin/sh\n[ "$3" = "{account}" ] && echo ops_token || exit 44\n')
    env.pop("USER", None)
    # WHEN a command runs under the wrapper without USER, as launchd may start it
    result = subprocess.run([SCRIPT, "ssh-add", "-l"], env=env, capture_output=True, text=True)
    # THEN the token is found and the agent holds the deploy key
    assert [line.split()[1] for line in result.stdout.splitlines()] == [fingerprint]


def test_vault_passphrase_file_is_set_when_the_caller_has_none(tmp_path):
    # GIVEN the wrapper in a checkout with ansible/.vault-pass, and no
    # ANSIBLE_VAULT_PASSWORD_FILE, as under plain nix-shell without direnv
    env, _ = wrapper_env(tmp_path)
    del env["ANSIBLE_VAULT_PASSWORD_FILE"]
    checkout = tmp_path / "checkout"
    (checkout / "scripts").mkdir(parents=True)
    (checkout / "ansible").mkdir()
    (checkout / "ansible" / ".vault-pass").write_text("x\n")
    script = checkout / "scripts" / SCRIPT.name
    script.write_text(SCRIPT.read_text())
    script.chmod(0o755)
    # WHEN a command runs under it
    result = subprocess.run([script, "sh", "-c", 'echo "$ANSIBLE_VAULT_PASSWORD_FILE"'],
                            env=env, capture_output=True, text=True)
    # THEN the command gets that file
    assert result.stdout.strip() == str(checkout.resolve() / "ansible" / ".vault-pass")
