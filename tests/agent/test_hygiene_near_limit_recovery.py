"""Near-limit recovery reaches the actual Codex client boundary, not a helper-only assertion.

The gateway turn-hold/adoption suite separately pins keeping the background worker
alive. These tests pin its two agent-side continuations: cooldown from an older
failed hygiene pass must allow one provider-proven rescue; an existing compressor
lease must defer without another summary or unchanged API resend.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from hermes_state import SessionDB
from run_agent import AIAgent


def _agent(tmp_path):
    db = SessionDB(db_path=tmp_path / "state.db")
    db.create_session("hygiene-near-limit", source="cli")
    with (
        patch("model_tools.get_tool_definitions", return_value=[]),
        patch("model_tools.check_toolset_requirements", return_value={}),
    ):
        agent = AIAgent(
            model="gpt-6-astra", provider="openai-codex", api_mode="codex_responses",
            api_key="test-token", base_url="https://chatgpt.com/backend-api/codex",
            session_db=db, session_id="hygiene-near-limit", quiet_mode=True,
            skip_context_files=True, skip_memory=True, max_iterations=4,
        )
    agent.client = MagicMock()
    agent._cached_system_prompt = "SYSTEM BYTE-STABLE"
    agent._build_system_prompt = lambda *_args, **_kwargs: "SYSTEM BYTE-STABLE"
    agent.compression_in_place = True
    agent._compression_feasibility_checked = True
    agent.save_trajectories = False
    agent.context_compressor.context_length = 272_000
    agent.context_compressor.threshold_tokens = 231_200
    agent.context_compressor.protect_first_n = 0
    agent.context_compressor.protect_last_n = 2
    agent._cleanup_task_resources = lambda *_: None
    return db, agent


def _overflow():
    err = Exception(
        "This model's maximum context length is 272000 tokens. However, "
        "your messages resulted in 273000 tokens. Please reduce the length of the messages."
    )
    err.status_code = 400
    return err


def _reply():
    return SimpleNamespace(
        output=[SimpleNamespace(type="message", content=[SimpleNamespace(type="output_text", text="recovered")])],
        usage=SimpleNamespace(input_tokens=4000, output_tokens=3, total_tokens=4003),
        status="completed", model="gpt-6-astra",
    )


def test_cooldown_allows_one_real_rescue_after_codex_overflow(tmp_path, monkeypatch):
    db, agent = _agent(tmp_path)
    agent.context_compressor.record_timeout_failure("old hygiene attempt", failure_kind="stalled")
    history = [
        {"role": "user" if i % 2 == 0 else "assistant", "content": f"record {i}: " + "project detail " * 200}
        for i in range(40)
    ]
    summary = SimpleNamespace(choices=[SimpleNamespace(
        message=SimpleNamespace(content="## Goal\nPreserve the current request.\n## Completed Actions\nReviewed project detail.\n"),
        finish_reason="stop",
    )])
    agent.client.responses.create.side_effect = [_overflow(), _reply()]
    monkeypatch.setattr("agent.retry_utils.jittered_backoff", lambda *a, **k: 0)
    with patch("agent.context_compressor.call_llm", return_value=summary) as summarize:
        result = agent.run_conversation("PRESERVE CURRENT REQUEST", conversation_history=history)
    assert result["completed"] is True
    assert result["final_response"] == "recovered"
    assert summarize.call_count == 1
    assert agent.client.responses.create.call_count == 2
    # The current Codex transport bypasses SDK coercion for wire input via
    # extra_body; compose exactly the final HTTP JSON merge used by the SDK.
    requests = [{**call.kwargs, **call.kwargs.get("extra_body", {})}
                for call in agent.client.responses.create.call_args_list]
    assert all(request["model"] == "gpt-6-astra" for request in requests)
    assert all("context_management" not in request for request in requests)
    assert all(request["instructions"] == "SYSTEM BYTE-STABLE" for request in requests)
    assert "PRESERVE CURRENT REQUEST" in str(requests[-1]["input"])
    assert len(str(requests[-1]["input"])) < len(str(requests[0]["input"]))
    assert not result.get("compression_exhausted")
    assert db.get_compression_failure_cooldown(agent.session_id) is None
    assert any("PRESERVE CURRENT REQUEST" in str(m.get("content")) for m in db.get_messages(agent.session_id))
    db.close()


def test_live_hygiene_lease_defers_without_summary_overlap_or_codex_resend(tmp_path):
    db, agent = _agent(tmp_path)
    assert db.try_acquire_compression_lock(agent.session_id, "detached-hygiene", ttl_seconds=120)
    history = [
        {"role": "user", "content": "original task"},
        {"role": "assistant", "content": "older answer"},
    ]
    agent.client.responses.create.side_effect = _overflow()
    try:
        with patch("agent.context_compressor.call_llm") as summarize:
            result = agent.run_conversation("KEEP THIS PENDING REQUEST", conversation_history=history)
        assert result["compression_deferred"] is True
        assert not result.get("compression_exhausted")
        assert result["failed"] is False
        assert agent.client.responses.create.call_count == 1
        summarize.assert_not_called()
        assert not db.try_acquire_compression_lock(agent.session_id, "would-overlap", ttl_seconds=120)
        assert db.get_compression_failure_cooldown(agent.session_id) is None
        assert any("KEEP THIS PENDING REQUEST" in str(m.get("content")) for m in db.get_messages(agent.session_id))
    finally:
        db.release_compression_lock(agent.session_id, "detached-hygiene")
        db.close()
