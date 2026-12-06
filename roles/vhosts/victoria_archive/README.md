# Victoria archive receiver

This opt-in role installs the SIT archive receiver on an explicitly nominated Debian amd64 host. It uses the VictoriaStack release's encrypted STS bootstrap, a 160 MiB tmpfs, and an S3FS mount for the SIT bucket. Fluxgate serves the archive on its existing HTTPS listener. The receiver uses a dedicated system user, and vmauth binds to loopback under its own systemd identity.

## Inputs

| Variable | Value |
| --- | --- |
| `victoria_archive_enabled` | Set to `true` for the nominated host. |
| `victoria_archive_target` | The exact hostname returned by the host's FQDN fact. |
| `victoria_archive_domain` | Archive HTTPS hostname. |
| `victoria_archive_tls_cert`, `victoria_archive_tls_key` | Optional explicit paths to a deployment-managed certificate and key already in `/etc/fluxgate/tls`. The certificate must cover the archive hostname. |
| `victoria_archive_release` | VictoriaStack release tag in the form `victoria-archive-vX.Y.Z`. |
| `victoria_archive_release_sha256` | SHA-256 of the published `victoria-archive-linux-amd64.tar.gz`. |
| `victoria_archive_vmauth_url` | HTTPS URL of the pinned VictoriaMetrics vmutils Linux amd64 archive containing `vmauth-prod`. |
| `victoria_archive_vmauth_sha256` | SHA-256 of the vmutils archive. |

Deliver the release's S3 bootstrap credential as root-owned mode 0600 `/etc/credstore.encrypted/victoria-archive-bootstrap`, encrypted on this host with the systemd credential name `archive-bootstrap`. Deliver the vmauth configuration in the same way as `/etc/credstore.encrypted/victoria-archive-auth` with credential name `auth.yaml`. Keep keys and passwords in the approved secret store and pass them through the provisioning process out of band. The default ingress files are `/etc/fluxgate/tls/<archive-hostname>.fullchain.pem` and `/etc/fluxgate/tls/<archive-hostname>.key`. For a certificate already managed on the host, set both TLS path variables to keep using the existing renewal path. The private key must be root-owned mode 0600. Fluxgate must already be running and import its site fragments.

## Pull and verify

Run on the nominated host through the existing administrative SSH path. Put the non-secret values from the approved deployment declaration in `/etc/ansible-pull/victoria-archive.yml`.

```sh
ansible-pull -U https://github.com/ai-workspace-infra/playbooks.git \
  -C "$PLAYBOOKS_COMMIT" -d /var/lib/ansible-pull/victoria-archive \
  -i localhost, -e @/etc/ansible-pull/victoria-archive.yml pull_victoria_archive.yml
```

Use `--check` for prerequisite validation. A successful deployment verifies the local listeners, the HTTPS certificate and rejection of anonymous writes. Then send one marked metric from the actual collector and verify the S3 object and the query on the isolated compute instance using the compute node's read-only S3 identity.

Running the same release with the same inputs converges the existing installation. The role backs up a changed archive site and restores it if ingress validation fails. For operational rollback, first pause the archive output at the collectors, then withdraw only the archive site and reload Fluxgate. Stop and disable the archive authentication and receiver units, then stop and disable `srv-victoria_archive.mount`. Leave the S3 objects and the collectors' realtime outputs available.
