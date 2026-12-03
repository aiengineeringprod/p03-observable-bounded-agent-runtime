# ADR 0003: Idempotency keys and the unknown-outcome rule

**Status:** accepted. **Decision:** create requests are idempotent per (tenant, key) with a body fingerprint. Side effects
are recorded per (tenant, key, tool). A side-effecting call is retried only with the same key, so a retry returns the first
result. When a response is lost and no retry remains, the run ends `unknown_outcome` (`UNKNOWN_REMOTE_OUTCOME`), and the
runtime does not claim success. **Consequences:** a reviewer must reconcile unknown outcomes; the runtime does not do it
automatically (deferred).
