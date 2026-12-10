# Vector agent

The `vhosts/vector-agent` role installs and configures the host Vector agent for
metrics and logs collection to the configured observability endpoint.

## Caddy metrics

Set `vector_caddy_metrics_enabled: true` only on hosts where Caddy's admin API
is bound to loopback and Caddy metrics collection is enabled. By default the
role scrapes `http://127.0.0.1:2019/metrics` every `vector_scrape_interval`
and sends the labeled series through the existing authenticated
Prometheus remote-write sink. The metrics endpoint is not exposed publicly.

The default is disabled so hosts without Caddy do not receive a failing scrape.
Set `vector_caddy_metrics_endpoint` only when the local Caddy admin listener
uses a different loopback address or port.

When Caddy metrics are enabled, Vector also asks the local blackbox exporter
to probe that endpoint. It maps the actual `probe_success` gauge to `up` with
the same Caddy job and instance labels. This makes dashboard instance
selection work and reports a failed HTTP probe as zero. The canonical
observability playbook installs the local blackbox exporter. Set
`vector_caddy_health_probe_enabled: false` if a caller does not provide it.

## Agent Proxy node identity

On hosts in the `agent_proxy` inventory group, `agent.id` in
`/etc/agent/account-agent.yaml` is the canonical node identity. The Vector
systemd override runs `vector-agent-domain-env` before every Vector start or
restart; it writes only `AGENT_PROXY_DOMAIN=<agent.id>` to a protected runtime
environment file. The Vector `instance`, `node`, and `service_domain` labels
use that value. `host` retains the OS/inventory hostname, while `job`,
`service`, and `component` identify the collector or application source.

Reapplying or upgrading this role reinstalls the helper, refreshes the systemd
override, validates the rendered Vector configuration, and restarts Vector
through its handler. A missing or invalid `agent.id` fails before Vector starts.
Duplicate IDs in one selected target set are rejected by the role preflight.

## Rollback

Set `vector_caddy_metrics_enabled: false` and redeploy the role. The Caddy
metrics source and transform are removed from the rendered Vector config; the
existing shared remote-write sink remains in place.

### Production OTLP enrollment

For an approved production host, provision its machine-encrypted systemd credential
`/etc/credstore.encrypted/vector-otlp-prod` with credential name `otlp.json` and JSON
`username` and `password` fields from the production Vault writer credential.
Then run the normal observability convergence play. The bridge reads already
collected Vector metrics and logs on loopback. Verify that both signals can be
read back from the archive before enrolling another host. To roll back, move the
encrypted enrollment file out of the enrollment path and reconverge. Stop the
bridge after the legacy sinks are restored.
