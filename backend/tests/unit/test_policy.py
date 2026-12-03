from app.agents.policy import decide


def state(role: str, key: str | None = None) -> dict:
    return {"role": role, "idempotency_key": key}


def test_reader_may_call_read_only_tools():
    assert decide(state("reader"), "policy_lookup") == (True, None, None)
    assert decide(state("reader"), "calculator")[0] is True


def test_reader_is_denied_the_side_effecting_tool_by_role():
    allowed, code, _ = decide(state("reader", "key-1"), "notify")
    assert (allowed, code) == (False, "ROLE_REQUIRED")


def test_side_effect_without_idempotency_key_is_denied_even_for_an_operator():
    allowed, code, _ = decide(state("operator"), "notify")
    assert (allowed, code) == (False, "SIDE_EFFECT_REQUIRES_IDEMPOTENCY_KEY")


def test_operator_with_key_may_notify():
    assert decide(state("operator", "key-1"), "notify") == (True, None, None)


def test_unregistered_tool_is_denied_by_default():
    allowed, code, _ = decide(state("steward"), "delete_tenant")
    assert (allowed, code) == (False, "TOOL_NOT_REGISTERED")
