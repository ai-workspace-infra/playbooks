# Fluxgate Vhost Role

Deploys pre-built **Fluxgate** (Rust + Cloudflare Pingora) release binaries to edge nodes without compiling on target hosts, configures Caddyfile-style vhosts (`h2c` over UDS + exporter prefix routing), enables the built-in Prometheus `/metrics` endpoint (`127.0.0.1:9102/metrics`), and validates configs via `fluxgate validate`.

## Key Variables

- `fluxgate_binary_src` / `fluxgate_download_url`: Local CI artifact path or release URL (`amd64` / `arm64`).
- `fluxgate_vhosts`: List of virtual host names sharing the TLS certificate.
- `fluxgate_metrics_listen`: Prometheus `/metrics` address (default `127.0.0.1:9102`).
- `fluxgate_replace_caddy`: Set `true` to stop/disable `caddy` and `haproxy` while preserving `/etc/caddy` configs untouched as fallback.

## Virtual XHTTP entrypoints

`pull_convergence.yml` calls `pull_fluxgate_virtual_entrypoints.yml` after fetching the regional GitOps declaration. The play reads `spec.fluxgate_virtual_entrypoints`, a map from virtual FQDN to physical FQDN, and selects entries whose owner matches the host's FQDN. It manages one separate fragment and uses the existing Fluxgate certificate and local Xray Unix socket. Only `/split` and its descendants are proxied. The aliases share the physical node's user authorization and metering.

The target needs a running Fluxgate with SIGHUP and config fingerprint metrics, a healthy Xray backend, and a certificate covering the aliases. To run this play on its own, pass the resolved GitOps file as `-e gitops_declaration_file=/path/to/topology.yaml`. Check mode validates the mapping and skips live convergence. Normal execution validates the full candidate, reloads when its fingerprint differs, and waits for the process to report the candidate. A failed apply restores the previous fragment.

Before DNS or subscription publication, check the candidate name against its assigned physical IP with the real VLESS/XHTTP client. For a reassignment, prepare and verify the new owner before cutting over DNS, and keep a working endpoint for clients still using the old cached answer. To retire the aliases, remove their publication first, then remove their mapping. The next pull clears the fragment when the node has no aliases left.
