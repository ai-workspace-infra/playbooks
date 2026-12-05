import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class AnsiblePullBootstrapTests(unittest.TestCase):
    def test_supports_debian_apt_and_redhat_dnf_families(self) -> None:
        playbook = (ROOT / "ansible_pull_bootstrap.yml").read_text(encoding="utf-8")

        self.assertIn("ansible_facts['os_family'] == 'Debian'", playbook)
        self.assertIn("ansible_facts['pkg_mgr'] == 'apt'", playbook)
        self.assertIn("ansible_facts['os_family'] == 'RedHat'", playbook)
        self.assertIn("ansible_facts['pkg_mgr'] in ['dnf', 'dnf5']", playbook)

    def test_installs_required_package_names_with_generic_package_module(self) -> None:
        playbook = (ROOT / "ansible_pull_bootstrap.yml").read_text(encoding="utf-8")

        self.assertIn("ansible.builtin.package:", playbook)
        self.assertIn("- git\n          - ansible-core", playbook)
        self.assertIn("ansible.builtin.apt:", playbook)
        self.assertIn("install_recommends: false", playbook)
        self.assertIn("cache_valid_time: 3600", playbook)

    def test_entrypoint_runs_locally_and_checks_ansible_pull(self) -> None:
        playbook = (ROOT / "ansible_pull_bootstrap.yml").read_text(encoding="utf-8")

        self.assertIn("hosts: localhost", playbook)
        self.assertIn("connection: local", playbook)
        self.assertIn("command -v ansible-pull", playbook)
        self.assertIn("--version", playbook)


if __name__ == "__main__":
    unittest.main()
