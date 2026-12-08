"""Rendered /etc/hosts: the box's own name, then each lan_hosts entry."""

import json
import os
import subprocess
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent.parent / "ansible/roles/common/templates/hosts.j2"


def render(tmp_path, lan_hosts):
    out = tmp_path / "hosts"
    extra = tmp_path / "vars.json"
    extra.write_text(json.dumps({"lan_hosts": lan_hosts, "pihole_hostname": "pihole",
                                 "ansible_default_ipv4": {"address": "192.168.0.2"}}))
    subprocess.run(
        ["ansible", "localhost", "-c", "local", "-m", "ansible.builtin.template",
         "-a", f"src={TEMPLATE} dest={out}", "-e", f"@{extra}",
         "-e", "ansible_python_interpreter=auto_silent"],
        check=True, capture_output=True, cwd=tmp_path,
        env={**os.environ, "ANSIBLE_NOCOLOR": "1"},
    )
    return [line.split() for line in out.read_text().splitlines()
            if line.strip() and not line.startswith(("#", "{#"))]


def test_own_name_maps_to_the_lan_address_with_no_lan_hosts(tmp_path):
    # GIVEN lan_hosts names nothing bare WHEN rendered THEN the hostname still
    # resolves, at the LAN address Pi-hole may hand to clients, not 127.0.1.1
    assert ["192.168.0.2", "pihole"] in render(tmp_path, [])


def test_each_lan_host_gets_its_names(tmp_path):
    lines = render(tmp_path, [{"ip": "192.168.0.1", "names": ["router.example.com"]}])
    assert lines[-1] == ["192.168.0.1", "router.example.com"]
