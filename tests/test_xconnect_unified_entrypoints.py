from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UnifiedEntrypointsTest(unittest.TestCase):
    def test_proxy_entrypoints_do_not_import_legacy_exporter(self):
        for name in ('deploy_xconnect_regional.yml', 'setup-agent-proxy-domain.yml'):
            with self.subTest(name=name):
                self.assertNotIn('import_playbook: deploy_xray_exporter.yml', (ROOT / name).read_text())

    def test_runtime_entrypoints_reject_split_mode_and_do_not_call_old_role(self):
        proxy = (ROOT / 'deploy_xray_proxy_server.yml').read_text()
        observation = (ROOT / 'deploy_observability_agent.yml').read_text()
        role = (ROOT / 'roles/vhosts/xconnect_proxy/tasks/main.yml').read_text()
        self.assertIn('Require the unified XConnect Proxy runtime', proxy)
        self.assertIn('Require unified XConnect Proxy metrics', observation)
        self.assertNotIn('name: vhosts/xray-exporter', observation)
        self.assertNotIn('import_tasks: standalone.yml', role)
        self.assertNotIn("'standalone'", role)


if __name__ == '__main__':
    unittest.main()
