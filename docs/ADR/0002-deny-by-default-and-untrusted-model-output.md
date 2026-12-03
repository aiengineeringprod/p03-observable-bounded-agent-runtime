# ADR 0002: Deny by default; model output is untrusted

**Status:** accepted. **Decision:** only tools in `tools/registry.py` can run, each with a minimum role. The model
cannot set tenant, caller or role: proposals containing those fields are rejected at validation, and tool arguments are
checked against each tool's strict schema. Authorization happens at the executor boundary, using the role stored on the
run, not on text from the model. Tool output and retrieved text are screened for instruction-like content, flagged in the
audit trail, and passed to the planner only as quoted data. **Consequences:** a planner that proposes an unregistered tool
ends the run as `policy_denied` rather than retrying.
