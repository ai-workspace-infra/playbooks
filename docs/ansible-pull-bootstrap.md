# Local Ansible Pull Runtime Bootstrap

`ansible_pull_bootstrap.yml` prepares the local Linux host to run scheduled or
manual `ansible-pull` work by ensuring `git` and `ansible-core` are installed.
It supports Debian-family hosts using APT and RedHat-family hosts using DNF or
DNF5. The Debian-family path refreshes package metadata when the cached index
is older than one hour.
APT does not install optional recommended packages, keeping the WSL bootstrap
limited to Ansible Core rather than the full Ansible bundle.

Run this entrypoint **on the target Linux host** because it uses a local
connection:

```sh
ansible-playbook -i localhost, -c local ansible_pull_bootstrap.yml
ansible-pull --version
```

On a fresh host without `ansible-playbook`, seed the two operating-system
packages once with that host's package manager, then run the playbook to verify
and converge the runtime. For Debian/WSL this is `apt-get update` followed by
`apt-get install -y git ansible-core`.

This entrypoint does not install or configure K3s, Flux, XConnect, a Git remote,
credentials, or a recurring systemd timer. Those capabilities have separate
owners and must be enabled through their own reviewed playbooks and declarations.
In WSL2, a systemd timer also does not by itself prove that Windows starts the
distribution after a host reboot; Windows startup and WSL readiness need separate
runtime verification.

The playbook is idempotent. It does not remove shared packages during rollback;
rollback consists of selecting the previous Playbooks revision and disabling
any separately configured pull timer if one was added later.
