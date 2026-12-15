# Observability Archive (JuiceFS + VictoriaArchive OTLP)

This opt-in role deploys and manages the standalone observability archive stack on an explicitly nominated Debian amd64 host, replacing the deprecated SIT S3FS + vmauth `victoria_archive` role.

## Single responsibility

Manage the lifecycle of the four tightly coupled host archive units behind Fluxgate:

1. `obs-archive-juicefs.service` — JuiceFS FUSE mount (`sqlite3://` by default, or external metadata URL)
2. `obs-ingest-receiver.service` — `victoria-archive-otlp` write endpoint (`-mode=ingest`)
3. `obs-archive-reader.service` — `victoria-archive-otlp` read-only query API (`-mode=read`)
4. `obs-archive-jfs-backup.{service,timer}` — daily metadata dump (`juicefs dump`) with local retention when using `sqlite3://`

It also supports controlled host decommissioning (`obs_archive_decommission: true`) after migrating traffic and SQLite metadata off an edge host.

## S3 Request-Cost Optimization Defaults

Observability archive paths are tuned by default to minimize S3 `PUT`, `GET`, `HEAD`, and `LIST` request counts:

- **Write coalescing (`--writeback`, `--upload-delay=60s`, `--max-uploads=4`)**: batches small telemetry writes in local SSD staging before uploading to object storage. Graceful shutdown (`umount`) flushes staged blocks before exit.
- **Local SSD read cache (`--cache-dir=/var/cache/victoria-archive-jfs`, `--cache-size=4096` MiB, `--cache-large-write`, `--cache-eviction=lru`, `--cache-expire=72h`)**: avoids repeated S3 `GET` requests for recently written or frequently queried blocks.
- **Metadata & directory caching (`--attr-cache=30s`, `--entry-cache=30s`, `--dir-entry-cache=30s`, `--open-cache=60s`, `--readdir-cache`, `--prefetch=1`)**: reduces FUSE/metadata round-trips and avoids speculative S3 prefetch amplification.
- **AWS metadata suppression (`AWS_EC2_METADATA_DISABLED=true`)** and bounded ingest concurrency (`obs_archive_ingest_concurrency: 4`).
- **Recommended upstream collector pairing**: configure OTLP exporters (e.g. Vector `otlphttp/archive`) with `batch.min_size >= 262144` (256 KiB) and `batch.flush_timeout >= 30s` so small batches are merged before reaching `obs-ingest-receiver`.

## Required Inputs

| Variable | Description |
| --- | --- |
| `obs_archive_enabled` | Set to `true` for the nominated host (or use `obs_archive_decommission: true` to retire an old host). |
| `obs_archive_target` | Exact FQDN matching `ansible_facts.fqdn`. |
| `obs_archive_ingest_domain` | HTTPS hostname for OTLP ingest (required when `obs_archive_ingest_enabled: true`). |
| `obs_archive_reader_domain` | HTTPS hostname for archive read API (required when `obs_archive_reader_enabled: true`). |
| `obs_archive_tls_cert`, `obs_archive_tls_key` | Default certificate and root-owned `0600` key paths under `/etc/fluxgate/tls` (or set per-service `obs_archive_ingest_tls_*` / `obs_archive_reader_tls_*`). |
| `obs_archive_jfs_url`, `obs_archive_jfs_sha256` | Pinned HTTPS URL and SHA-256 of the JuiceFS Linux amd64 tarball. |
| `obs_archive_otlp_url`, `obs_archive_otlp_sha256` | Pinned HTTPS URL and SHA-256 of the `victoria-archive-otlp` Linux amd64 tarball. |

## Prerequisites (Three-Role / Secret Boundary)

- Fluxgate is already installed, running, and imports `/etc/fluxgate/conf.d/*.conf`.
- Encrypted systemd credentials exist as root-owned mode `0600` files:
  - `/etc/credstore.encrypted/victoria-archive-bootstrap`
  - `/etc/credstore.encrypted/obs-ingest-auth` (when `obs_archive_ingest_enabled: true`)
  - `/etc/credstore.encrypted/obs-archive-auth` (when `obs_archive_reader_enabled: true`)
- S3 endpoint/profile config exists at `obs_archive_aws_config_file` (`/etc/victoria-archive-jfs/aws-config`, root-owned mode `0600`).
- When using `sqlite3://`, the initialized `meta.db` (either newly formatted or migrated from the previous host after clean unmount) exists at `obs_archive_meta_dir/meta.db`.

## Verification & Idempotency

- Use `--check` for prerequisite validation (target FQDN, Fluxgate status, TLS certificate chain/hostname/key match, `0600` credentials).
- Normal convergence verifies `findmnt` reports `fuse.juicefs` on `obs_archive_mount_point`, loopback listeners on `127.0.0.1:18438` and `127.0.0.1:18439` are active, Fluxgate passes reload/config check, and anonymous HTTPS requests are rejected with `401`.
- Re-running with identical inputs converges cleanly without restarting unchanged services.

## Migration & Decommission Order (SQLite Metadata)

Because `sqlite3://` supports only a single writer/mount host at a time:

1. Provision the new standalone host (recommended >= 2 vCPU, >= 4 GiB RAM, local SSD cache) with credentials and TLS certs, then run `--check`.
2. During a brief write-drain window on the old host, stop `obs-ingest-receiver` and `obs-archive-reader`, then stop `obs-archive-juicefs` so `juicefs umount` flushes writeback blocks and checkpoints `meta.db-wal`.
3. Copy `meta.db` cleanly to `obs_archive_meta_dir/meta.db` on the new host and run `pull_obs_archive.yml`.
4. Switch DNS (`obs_archive_ingest_domain`, `obs_archive_reader_domain`) via IaC/GitOps to the new host and verify collector ingestion.
5. Run `pull_obs_archive.yml` with `obs_archive_decommission: true` (and `obs_archive_target: <old-fqdn>`) on the old host to stop/disable units and withdraw Fluxgate site fragments without deleting remote S3 data.
