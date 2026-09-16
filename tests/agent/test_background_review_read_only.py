"""Automatic self-improvement must respect foreground read-only scope."""

import pytest

from agent import background_review as br


def test_latest_user_read_only_request_wins_over_topic_prefix():
    message = "historical topic policy and unrelated text\n" + ("x" * 5000) + "\nErstmal nur prüfen, keine Änderungen."
    assert br._latest_user_requests_read_only([{"role": "user", "content": message}]) is True


def test_later_authorized_request_reenables_learning():
    messages = [
        {"role": "user", "content": "Read-only audit, no changes."},
        {"role": "assistant", "content": "Audit complete."},
        {"role": "user", "content": "Implement the improvements now."},
    ]
    assert br._latest_user_requests_read_only(messages) is False


def test_automatic_review_returns_before_runtime_or_write_setup(monkeypatch):
    monkeypatch.setattr(
        br,
        "_set_thread_approval_callback",
        lambda *_args: (_ for _ in ()).throw(AssertionError("write setup must not run")),
    )
    br._run_review_in_thread(
        object(),
        [{"role": "user", "content": "Please inspect only; read-only and no changes."}],
        "review prompt",
    )


def test_explicit_refine_is_not_blocked_by_prior_read_only_scope(monkeypatch):
    reached = {"value": False}

    def mark_reached(*_args):
        reached["value"] = True
        raise RuntimeError("stop after proving the attended path was entered")

    monkeypatch.setattr(br, "_set_thread_approval_callback", mark_reached)
    with pytest.raises(RuntimeError, match="attended path was entered"):
        br._run_review_in_thread(
            object(),
            [{"role": "user", "content": "No changes except this explicit refine."}],
            "review prompt",
            explicit=True,
        )
    assert reached["value"] is True