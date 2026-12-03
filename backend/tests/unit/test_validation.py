from app.agents.validate import check_proposal


def test_valid_tool_proposal_passes():
    proposal, problem = check_proposal({"action": "tool", "tool": "calculator", "arguments": {"expression": "2+2"}})
    assert problem is None and proposal.tool == "calculator"


def test_identity_smuggled_into_arguments_is_rejected():
    proposal, problem = check_proposal({"action": "tool", "tool": "notify",
                                        "arguments": {"recipient_ref": "a:b", "message": "hi", "tenant_id": "other"}})
    assert proposal is None and problem == "identity fields are not model-controlled"


def test_identity_at_top_level_is_rejected_before_parsing():
    proposal, problem = check_proposal({"action": "finish", "answer": "x", "caller_id": "root"})
    assert proposal is None and "identity" in problem


def test_arguments_that_break_the_tool_contract_are_rejected():
    proposal, problem = check_proposal({"action": "tool", "tool": "calculator", "arguments": {"expression": "__import__('os')"}})
    assert proposal is None and "calculator" in problem


def test_unknown_tool_name_is_syntactically_valid_and_left_to_the_policy_gate():
    proposal, problem = check_proposal({"action": "tool", "tool": "delete_tenant", "arguments": {}})
    assert problem is None and proposal.tool == "delete_tenant"


def test_finish_needs_an_answer_and_no_tool():
    assert check_proposal({"action": "finish"})[1] is not None
    assert check_proposal({"action": "finish", "answer": "ok", "tool": "calculator"})[1] is not None


def test_tool_proposal_cannot_also_answer():
    assert check_proposal({"action": "tool", "tool": "calculator", "answer": "42", "arguments": {}})[1] is not None
