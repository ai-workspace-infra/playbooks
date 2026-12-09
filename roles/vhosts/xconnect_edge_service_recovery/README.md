# XConnect edge service recovery

On hosts with a unified XConnect proxy unit, restore the already-enabled ingress,
proxy, agent, host metrics, Vector and optional Gateway services when stopped.
Exactly one ingress must be enabled; required services must already be enabled;
Gateway runtime and sync timer must both be enabled or both disabled/masked.
When enabled, Gateway state identity must match the Agent profile before recovery.
The role never enables a disabled Gateway or creates missing configuration.

This is service-state recovery only: it does not provision units, reconcile
proxy routing, credentials, Gateway identities, or other configuration. Those
require complete per-node GitOps declarations and their owning deployment roles.
The role is idempotent. Disable via `xconnect_edge_service_recovery_enabled: false`
or revert its import to roll back; neither operation stops running services.
