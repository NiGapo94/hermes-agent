"""Gateway batching must preserve the shared no-redundant-reply policy."""
from gateway.run import GatewayRunner, _format_gateway_process_notification
from gateway.response_filters import is_intentional_silence_response


def test_process_batch_keeps_result_and_exact_silence_contract():
    text = GatewayRunner._format_coalesced_process_completions([
        ("", {"session_id": "a", "exit_code": 0, "output": "success proof"}, None),
        ("", {"session_id": "b", "exit_code": 1, "output": "new failure proof"}, None),
    ])
    assert "NO_REPLY" in text
    assert "success proof" in text and "new failure proof" in text


def test_delegation_gateway_and_batch_share_contract():
    text = _format_gateway_process_notification({"type": "async_delegation", "summary": "result proof"})
    assert text is not None and "NO_REPLY" in text and "result proof" in text
    combined = GatewayRunner._format_coalesced_async_delegations([text, "another result"])
    assert "NO_REPLY" in combined and "another result" in combined


def test_silence_is_filtered_but_actual_failure_is_not():
    assert is_intentional_silence_response("NO_REPLY")
    assert not is_intentional_silence_response("A new failure needs attention.")
