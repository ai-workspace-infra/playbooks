"""Narrow SSH-backed kubectl adapter for the workload identity collector.

The caller must obtain host and known_hosts from an independently verified CMDB
and provider host-key attestation. SSH agent authentication is supplied by the
caller. No credential values or kubeconfig are copied to disk or logged.
"""
import ipaddress
from pathlib import Path
import shlex
import re
import subprocess

from cluster_identity import ClusterError


class RemoteKubectl:
    def __init__(self, host, known_hosts, identity, runtime, ssh_user, env=None, wsl_distribution=None, wsl_user=None):
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise ClusterError('verified node address required') from None
        if address.is_unspecified or address.is_multicast:
            raise ClusterError('invalid node address')
        path = Path(known_hosts).resolve()
        if not path.is_file() or path.stat().st_size == 0:
            raise ClusterError('provider-attested host keys required')
        if runtime not in {'k3s', 'kubernetes', 'wsl-k3s'}:
            raise ClusterError('unsupported Kubernetes runtime')
        if not isinstance(ssh_user, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]{0,31}', ssh_user):
            raise ClusterError('invalid SSH management user')
        if runtime == 'wsl-k3s':
            if not isinstance(wsl_distribution, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}', wsl_distribution):
                raise ClusterError('explicit WSL distribution required')
            if not isinstance(wsl_user, str) or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', wsl_user):
                raise ClusterError('explicit WSL management user required')
        elif wsl_distribution is not None or wsl_user is not None:
            raise ClusterError('WSL parameters require the WSL runtime')
        self.wsl_distribution, self.wsl_user = wsl_distribution, wsl_user
        self.host, self.known_hosts, self.identity, self.runtime, self.ssh_user, self.env = str(address), str(path), identity, runtime, ssh_user, env

    def __call__(self, *args):
        identity = self.identity
        fixed = {
            ('get', 'namespace', 'kube-system', '-o', 'json'),
            ('get', 'nodes', '-o', 'json'),
            ('get', 'serviceaccount', identity.service_account, '-n', identity.namespace, '-o', 'json'),
            ('get', 'serviceaccount', identity.probe_service_account, '-n', identity.namespace, '-o', 'json'),
            ('get', '--raw', '/.well-known/openid-configuration'),
            ('get', '--raw', '/openid/v1/jwks'),
            ('create', 'token', identity.service_account, '-n', identity.namespace, '--audience', identity.audience, '--duration', '600s'),
            ('create', 'token', identity.service_account, '-n', identity.namespace, '--audience', identity.denied_audience, '--duration', '600s'),
            ('create', 'token', identity.probe_service_account, '-n', identity.namespace, '--audience', identity.audience, '--duration', '600s'),
        }
        if tuple(args) not in fixed:
            raise ClusterError('kubectl operation outside identity allowlist')
        if self.runtime in {'k3s', 'wsl-k3s'}:
            # K3s keeps its administrator kubeconfig root-only.  A non-root
            # operator must use the host's explicitly granted, non-interactive
            # k3s sudo rule; never widen kubeconfig file permissions or fall
            # back to the operator's unrelated Kubernetes identity.
            linux_user = self.wsl_user if self.runtime == 'wsl-k3s' else self.ssh_user
            executable = (('sudo', '-n', 'k3s', 'kubectl') if linux_user != 'root'
                          else ('env', '-u', 'KUBECONFIG', 'k3s', 'kubectl'))
        else:
            executable = ('kubectl',)
        if self.runtime == 'wsl-k3s':
            # All dynamic values have been validated and the operation is
            # allowlisted; no shell metacharacters or free-form command exist.
            remote = ' '.join(('wsl.exe', '-d', self.wsl_distribution, '-u', self.wsl_user, '--', *executable, *args))
        else:
            remote = shlex.join((*executable, *args))
        command = ['ssh', '-F', '/dev/null', '-o', 'BatchMode=yes',
                   '-o', 'StrictHostKeyChecking=yes', '-o', 'GlobalKnownHostsFile=/dev/null',
                   '-o', 'UserKnownHostsFile=' + self.known_hosts,
                   '-o', 'ForwardAgent=no', '-o', 'ClearAllForwardings=yes',
                   '-o', 'PermitLocalCommand=no', '-o', 'PasswordAuthentication=no',
                   '-o', 'ConnectTimeout=15', '-l', self.ssh_user, self.host, remote]
        try:
            result = subprocess.run(command, text=True, capture_output=True, timeout=45, check=False, env=self.env)
        except (OSError, subprocess.TimeoutExpired):
            raise ClusterError('verified host operation failed') from None
        if result.returncode:
            raise ClusterError('verified host operation failed')
        return result.stdout.strip()
