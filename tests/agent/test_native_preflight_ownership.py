from types import SimpleNamespace

from agent.turn_context import (
    _local_emergency_preflight_required,
    _native_responses_owns_preflight,
)


def _agent(**overrides):
    values = {
        "api_mode": "codex_responses",
        "provider": "openai-codex",
        "base_url": "https://chatgpt.com/backend-api/codex",
        "model": "gpt-5.6-sol",
        "compression_enabled": True,
        "compression_checkpoint_required": False,
        "codex_responses_native_compaction": True,
        "codex_responses_compact_threshold": 120_000,
        "context_compressor": SimpleNamespace(
            context_length=272_000,
            threshold_tokens=263_840,
        ),
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_native_responses_owns_preflight_with_safe_context_headroom():
    assert _native_responses_owns_preflight(_agent(), 233_567) is True


def test_native_ownership_is_not_revoked_by_a_rough_overflow_estimate():
    assert _native_responses_owns_preflight(_agent(), 258_399) is True
    assert _local_emergency_preflight_required(_agent(), 258_399) is False
    assert _native_responses_owns_preflight(_agent(), 529_905) is True
    assert _local_emergency_preflight_required(_agent(), 529_905) is False


def test_ineligible_route_uses_local_emergency_near_hard_limit():
    agent = _agent(api_mode="chat_completions")
    assert _native_responses_owns_preflight(agent, 258_400) is False
    assert _local_emergency_preflight_required(agent, 258_400) is True


def test_ineligible_route_keeps_local_compression():
    assert (
        _native_responses_owns_preflight(
            _agent(api_mode="chat_completions"),
            233_567,
        )
        is False
    )


def test_checkpoint_required_keeps_local_compression_authoritative():
    assert (
        _native_responses_owns_preflight(
            _agent(compression_checkpoint_required=True),
            233_567,
        )
        is False
    )