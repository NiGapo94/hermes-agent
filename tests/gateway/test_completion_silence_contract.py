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


def test_delegation_gateway_and_batch_share_contract(monkeypatch):
    """Exercise upstream's claimed delivery path, not the retired formatting helper."""
    import asyncio
    from unittest.mock import AsyncMock
    import tools.async_delegation as delegations

    text = _format_gateway_process_notification({"type": "async_delegation", "summary": "result proof"})
    assert text is not None and "NO_REPLY" in text and "result proof" in text
    runner = object.__new__(GatewayRunner)
    runner._completion_delivery_identity = lambda evt: None
    runner._completion_delivery_ready = AsyncMock(return_value=True)
    runner._deliver_completion_notification = AsyncMock(return_value=True)
    monkeypatch.setattr(delegations, "claim_event_delivery", lambda *args: "test-claim")
    group = [
        {"type": "async_delegation", "summary": "result proof"},
        {"type": "async_delegation", "summary": "another result"},
    ]
    assert asyncio.run(runner._deliver_async_delegation_group_scoped(group)) is True
    runner._deliver_completion_notification.assert_awaited_once()
    args, kwargs = runner._deliver_completion_notification.call_args
    combined = args[0]
    assert "NO_REPLY" in combined and "another result" in combined
    assert "previously undelivered requested result once" in combined
    assert kwargs["sibling_claims"] == [(group[1], "test-claim")]


def test_silence_is_filtered_but_actual_failure_is_not():
    assert is_intentional_silence_response("NO_REPLY")
    assert not is_intentional_silence_response("A new failure needs attention.")
