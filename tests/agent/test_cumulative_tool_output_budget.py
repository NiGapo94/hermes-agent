"""Regression tests for cumulative, append-only tool-output budgeting."""

from types import SimpleNamespace

from agent.tool_executor import (
    _cumulative_tool_result_threshold,
    _record_inline_tool_result_chars,
)
from agent.turn_context import _PER_TURN_RESET_STATE
from tools.budget_config import BudgetConfig
from tools.registry import registry
import tools.file_tools  # noqa: F401  # registers search_files


def test_cumulative_budget_spills_a_later_large_result():
    agent = SimpleNamespace(_turn_inline_tool_result_chars=80)
    budget = BudgetConfig(default_result_size=1_000, turn_budget=100, preview_size=10)

    assert _cumulative_tool_result_threshold(agent, "x" * 19, budget) is None
    assert _cumulative_tool_result_threshold(agent, "x" * 21, budget) == 0


def test_cumulative_budget_keeps_tiny_results_inline():
    agent = SimpleNamespace(_turn_inline_tool_result_chars=100)
    budget = BudgetConfig(default_result_size=1_000, turn_budget=100, preview_size=10)

    assert _cumulative_tool_result_threshold(agent, "tiny", budget) is None


def test_inline_accounting_counts_text_payloads_only():
    agent = SimpleNamespace(_turn_inline_tool_result_chars=3)
    _record_inline_tool_result_chars(agent, "abcd")
    _record_inline_tool_result_chars(
        agent,
        [{"type": "text", "text": "hello"}, {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}],
    )
    assert agent._turn_inline_tool_result_chars == 12


def test_turn_prologue_resets_cumulative_output_counter():
    assert dict(_PER_TURN_RESET_STATE)["_turn_inline_tool_result_chars"] == 0


def test_search_files_has_bounded_inline_result_budget():
    assert registry.get_max_result_size("search_files", default=100_000) == 16_000
