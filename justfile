# Task runner. Run inside the nix env (direnv, or `nix-shell --run 'just <recipe>'`).

# Pass recipe arguments through as "$@", so quoted values like -e 'a=1 b=2' stay whole.
set positional-arguments

# List available recipes.
default:
    @just --list

# Lint the Python helper scripts (ruff) and the Ansible playbooks/roles.
lint:
    ruff check .
    cd ansible && ansible-lint

# Quick check: ruff lint + fast unit tests (`lint` adds ansible-lint).
check:
    ruff check .
    just test

# Auto-fix what ruff can (import order, simple lints), then report the rest.
fix:
    ruff check --fix .

# Fast unit tests (end-to-end container tests skip unless PIHOLE_IT=1).
test:
    pytest -q

# Needs docker or podman on PATH; pulls the pinned pihole image on first run.
[doc("Full test suite incl. end-to-end tests against a real Pi-hole container")]
test-full:
    PIHOLE_IT=1 pytest -q

# Pass --tags to limit it. Recipes that reach the Pi run under
# scripts/with-deploy-key.sh, so they need no Touch ID when a 1Password
# service account token is set up (README "Unattended runs").
[doc("Apply this repo's configuration to the Pi")]
deploy *args:
    cd ansible && ../scripts/with-deploy-key.sh ansible-playbook site.yml "$@"

# Additions and deletions both, so the UI can be where you work. Writes into
# ansible/roles/pihole/files/; review with `git diff` before committing. Never
# touches the Pi. Declines to prune a file the box holds nothing of, and says
# so; re-run as `just mirror force=true` if everything really was deleted.
[doc("Capture changes made by hand in the admin UI into the config files")]
mirror force="false":
    cd ansible && ../scripts/with-deploy-key.sh ansible-playbook mirror.yml -e mirror_force_prune={{force}}

# Run after committing the mirror diff AND deploying it: adopt refuses while the
# Pi is reconciling from config files other than the ones you just reviewed.
[doc("Hand entries captured by `just mirror` over to the reconciler")]
adopt:
    cd ansible && ../scripts/with-deploy-key.sh ansible-playbook adopt.yml

[doc("Check the live Pi's health and drift")]
verify:
    cd ansible && ../scripts/with-deploy-key.sh ansible-playbook verify.yml
