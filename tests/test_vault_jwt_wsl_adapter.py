import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

FILES = Path(__file__).resolve().parents[1] / 'roles/vhosts/vault_jwt_workload_identity/files'
sys.path.insert(0, str(FILES))
spec = importlib.util.spec_from_file_location('wsl_remote_kubectl', FILES / 'remote_kubectl.py')
remote = importlib.util.module_from_spec(spec)
spec.loader.exec_module(remote)
from vault_contract import IdentitySpec


class WslAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.known = Path(self.tmp.name) / 'known_hosts'
        self.known.write_text('test host key\n')
        self.identity = IdentitySpec('jwt-test', 'reader', 'reader', 'test-ns', 'reader', 'vault', 'wrong', 'probe', 'kv/data/a', 'kv/data/b')

    def adapter(self, **kwargs):
        options = {'wsl_distribution': 'Debian', 'wsl_user': 'operator'}
        options.update(kwargs)
        return remote.RemoteKubectl('192.0.2.1', self.known, self.identity, 'wsl-k3s', 'Administrator', **options)

    def test_allowlisted_read_uses_windows_ssh_and_nonroot_wsl(self):
        with patch.object(remote.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', '')) as run:
            self.adapter()('get', 'nodes', '-o', 'json')
        argv = run.call_args.args[0]
        self.assertIn('StrictHostKeyChecking=yes', argv)
        self.assertIn('ForwardAgent=no', argv)
        self.assertEqual(argv[-1], 'wsl.exe -d Debian -u operator -- sudo -n k3s kubectl get nodes -o json')

    def test_bootstrap_root_and_rejected_operations(self):
        with patch.object(remote.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, '{}', '')) as run:
            instance = self.adapter(wsl_user='root')
            instance('get', 'nodes', '-o', 'json')
            self.assertEqual(run.call_args.args[0][-1], 'wsl.exe -d Debian -u root -- env -u KUBECONFIG k3s kubectl get nodes -o json')
            with self.assertRaises(remote.ClusterError):
                instance('delete', 'namespace', 'test-ns')
            self.assertEqual(run.call_count, 1)

    def test_shell_metacharacters_and_missing_values_are_rejected(self):
        for key, value in [('wsl_distribution', 'Debian & whoami'), ('wsl_distribution', None), ('wsl_user', 'root;id'), ('wsl_user', None)]:
            with self.subTest(key=key, value=value), self.assertRaises(remote.ClusterError):
                self.adapter(**{key: value})


if __name__ == '__main__':
    unittest.main()
