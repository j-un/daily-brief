"""scripts/llm_cli.py の unit test。

実 CLI は呼ばず、run にフェイクを注入する。
scripts/ はパッケージではないため importlib.util.spec_from_file_location で
llm_cli.py を直接ロードする。
"""

import importlib.util
import json
from pathlib import Path

import pytest

_SPEC_PATH = Path(__file__).parent.parent / "scripts" / "llm_cli.py"
_spec = importlib.util.spec_from_file_location("llm_cli", _SPEC_PATH)
assert _spec is not None and _spec.loader is not None
llm_cli = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(llm_cli)

call_llm = llm_cli.call_llm
normalize_usage = llm_cli.normalize_usage
usage_has_data = llm_cli.usage_has_data
format_usage_line = llm_cli.format_usage_line
format_usage_report = llm_cli.format_usage_report
format_usage_files_report = llm_cli.format_usage_files_report
format_usage_footer = llm_cli.format_usage_footer
usage_label = llm_cli.usage_label


class FakeProcess:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class FakeRun:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self._result = FakeProcess(returncode, stdout, stderr)
        self.cmd = None

    def __call__(self, cmd, **kwargs):
        self.cmd = cmd
        return self._result


class TestCallLlm:
    def test_claude_json_returns_result_usage_cost(self):
        payload = {
            "result": "picked articles",
            "usage": {"input_tokens": 10, "output_tokens": 4},
            "total_cost_usd": 0.0123,
            "is_error": False,
        }
        fake = FakeRun(stdout=json.dumps(payload))
        text, usage, cost = call_llm(
            "prompt", role="select", provider="claude", run=fake
        )
        assert text == "picked articles"
        assert usage == {
            "input_tokens": 10,
            "output_tokens": 4,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }
        assert cost == 0.0123

    def test_cursor_json_normalizes_camelcase_usage(self):
        payload = {
            "result": "picked",
            "usage": {
                "inputTokens": 8811,
                "outputTokens": 53,
                "cacheReadTokens": 5440,
                "cacheWriteTokens": 0,
            },
            "is_error": False,
        }
        fake = FakeRun(stdout=json.dumps(payload))
        text, usage, cost = call_llm(
            "prompt", role="select", provider="cursor", run=fake
        )
        assert text == "picked"
        assert usage == {
            "input_tokens": 8811,
            "output_tokens": 53,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 5440,
        }
        assert cost is None

    def test_cursor_json_without_usage_or_cost(self):
        payload = {"result": "summaries here", "is_error": False}
        fake = FakeRun(stdout=json.dumps(payload))
        text, usage, cost = call_llm(
            "prompt", role="summarize", provider="cursor", run=fake
        )
        assert text == "summaries here"
        assert usage == {}
        assert cost is None

    def test_is_error_true_raises(self):
        payload = {"result": "boom", "is_error": True}
        fake = FakeRun(stdout=json.dumps(payload))
        with pytest.raises(RuntimeError, match="boom"):
            call_llm("prompt", role="select", provider="claude", run=fake)

    def test_nonzero_returncode_raises(self):
        fake = FakeRun(returncode=2, stderr="fail")
        with pytest.raises(RuntimeError, match="exited with 2"):
            call_llm("prompt", role="select", provider="claude", run=fake)

    def test_env_cursor_builds_agent_argv_for_select(self, monkeypatch):
        monkeypatch.setenv("DAILY_BRIEF_LLM", "cursor")
        monkeypatch.delenv("DAILY_BRIEF_SELECT_MODEL", raising=False)
        fake = FakeRun(stdout=json.dumps({"result": "ok", "is_error": False}))
        call_llm("prompt", role="select", provider=None, run=fake)
        argv = fake.cmd
        assert argv[0] == "agent"
        assert "-p" in argv or "--print" in argv
        assert "--mode" in argv
        assert "ask" in argv
        assert "--output-format" in argv
        assert "json" in argv
        assert "--force" not in argv
        assert argv[argv.index("--model") + 1] == "grok-4.7-high"

    def test_cursor_summarize_uses_composer_model(self, monkeypatch):
        monkeypatch.delenv("DAILY_BRIEF_SUMMARIZE_MODEL", raising=False)
        fake = FakeRun(stdout=json.dumps({"result": "ok", "is_error": False}))
        call_llm("prompt", role="summarize", provider="cursor", run=fake)
        argv = fake.cmd
        assert argv[argv.index("--model") + 1] == "composer-2.5"

    def test_invalid_env_provider_raises(self, monkeypatch):
        monkeypatch.setenv("DAILY_BRIEF_LLM", "bogus")
        with pytest.raises(ValueError):
            call_llm("prompt", role="select", provider=None, run=FakeRun())

    def test_invalid_role_raises(self):
        with pytest.raises(ValueError):
            call_llm("prompt", role="nope", provider="claude", run=FakeRun())

    def test_grok_select_returns_text_and_builds_argv(self, monkeypatch):
        monkeypatch.delenv("DAILY_BRIEF_SELECT_MODEL", raising=False)
        payload = {
            "text": "pong",
            "stopReason": "end_turn",
            "usage": {
                "input_tokens": 3,
                "output_tokens": 1,
                "cache_read_input_tokens": 4,
                "cache_creation_input_tokens": 5,
                "reasoning_tokens": 9,
            },
        }
        fake = FakeRun(stdout=json.dumps(payload))
        text, usage, cost = call_llm(
            "prompt", role="select", provider="grok", run=fake
        )
        assert text == "pong"
        assert cost is None
        assert usage == {
            "input_tokens": 3,
            "output_tokens": 1,
            "cache_creation_input_tokens": 5,
            "cache_read_input_tokens": 4,
        }
        argv = fake.cmd
        assert argv[0] == "grok"
        assert argv[argv.index("-p") + 1] == "prompt"
        assert argv[argv.index("-m") + 1] == "grok-4.7"
        assert argv[argv.index("--output-format") + 1] == "json"
        assert argv[argv.index("--max-turns") + 1] == "2"
        assert argv[argv.index("--cwd") + 1]
        assert argv[argv.index("--disallowed-tools") + 1] == (
            llm_cli._GROK_DISALLOWED_TOOLS
        )
        disallowed = set(llm_cli._GROK_DISALLOWED_TOOLS.split(","))
        assert {
            "run_terminal_cmd",
            "execute_tool_call",
            "glob_tool_call",
            "send_to_agent_tool_call",
            "ask_question_tool_call",
            "get_mcp_tools_tool_call",
            "mcp_tool_call",
        } <= disallowed
        for flag in (
            "--no-subagents",
            "--no-plan",
            "--no-memory",
            "--disable-web-search",
            "--verbatim",
        ):
            assert flag in argv
        assert argv[argv.index("--effort") + 1] == "high"
        assert "--yolo" not in argv
        assert "--no-auto-update" not in argv
        assert "--always-approve" not in argv

    def test_grok_summarize_omits_effort(self, monkeypatch):
        monkeypatch.delenv("DAILY_BRIEF_SUMMARIZE_MODEL", raising=False)
        payload = {
            "text": "pong",
            "stopReason": "end_turn",
            "total_cost_usd": 0.5,
        }
        fake = FakeRun(stdout=json.dumps(payload))
        text, usage, cost = call_llm(
            "prompt", role="summarize", provider="grok", run=fake
        )
        assert text == "pong"
        assert usage == {}
        assert cost == 0.5
        argv = fake.cmd
        assert argv[argv.index("-m") + 1] == "composer-2.5"
        assert "--effort" not in argv

    def test_grok_model_env_overrides_default(self, monkeypatch):
        monkeypatch.setenv("DAILY_BRIEF_SELECT_MODEL", "custom-grok")
        fake = FakeRun(
            stdout=json.dumps({"text": "ok", "stopReason": "end_turn"})
        )
        call_llm("prompt", role="select", provider="grok", run=fake)
        assert fake.cmd[fake.cmd.index("-m") + 1] == "custom-grok"
        assert fake.cmd[fake.cmd.index("--effort") + 1] == "high"

    def test_grok_bad_stop_raises(self):
        payload = {"text": "", "stopReason": "max_turn_requests"}
        fake = FakeRun(stdout=json.dumps(payload))
        with pytest.raises(RuntimeError, match="max_turn_requests"):
            call_llm("prompt", role="summarize", provider="grok", run=fake)

    def test_grok_type_error_raises_even_when_stop_is_end_turn(self):
        payload = {
            "type": "error",
            "stopReason": "end_turn",
            "text": "should not return",
            "message": "Couldn't start session",
        }
        fake = FakeRun(stdout=json.dumps(payload))
        with pytest.raises(RuntimeError, match="Couldn't start session"):
            call_llm("prompt", role="summarize", provider="grok", run=fake)

    def test_grok_missing_text_raises(self):
        fake = FakeRun(stdout=json.dumps({"stopReason": "end_turn"}))
        with pytest.raises(RuntimeError):
            call_llm("prompt", role="summarize", provider="grok", run=fake)

    def test_grok_nonzero_exit_raises(self):
        fake = FakeRun(returncode=1, stderr="fail")
        with pytest.raises(RuntimeError, match="exited with 1"):
            call_llm("prompt", role="select", provider="grok", run=fake)

    def test_autodetect_order_is_claude_agent_grok(self, monkeypatch):
        monkeypatch.delenv("DAILY_BRIEF_LLM", raising=False)
        present = {"claude", "agent", "grok"}

        def which(name):
            return f"/bin/{name}" if name in present else None

        monkeypatch.setattr(llm_cli.shutil, "which", which)

        claude = FakeRun(stdout=json.dumps({"result": "ok", "is_error": False}))
        call_llm("prompt", role="summarize", provider=None, run=claude)
        assert claude.cmd[0] == "claude"

        present.remove("claude")
        cursor = FakeRun(stdout=json.dumps({"result": "ok", "is_error": False}))
        call_llm("prompt", role="summarize", provider=None, run=cursor)
        assert cursor.cmd[0] == "agent"

        present.remove("agent")
        grok = FakeRun(
            stdout=json.dumps({"text": "pong", "stopReason": "end_turn"})
        )
        call_llm("prompt", role="summarize", provider=None, run=grok)
        assert grok.cmd[0] == "grok"

    def test_autodetect_raises_when_no_cli(self, monkeypatch):
        monkeypatch.delenv("DAILY_BRIEF_LLM", raising=False)
        monkeypatch.setattr(llm_cli.shutil, "which", lambda name: None)
        with pytest.raises(RuntimeError, match="grok"):
            call_llm("prompt", role="select", provider=None, run=FakeRun())


class TestNormalizeUsage:
    def test_cursor_camelcase(self):
        raw = {
            "inputTokens": 100,
            "outputTokens": 20,
            "cacheReadTokens": 50,
            "cacheWriteTokens": 10,
        }
        assert normalize_usage(raw) == {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 10,
            "cache_read_input_tokens": 50,
        }

    def test_claude_snake_case(self):
        raw = {
            "input_tokens": 10,
            "cache_creation_input_tokens": 9447,
            "cache_read_input_tokens": 12212,
            "output_tokens": 45,
        }
        assert normalize_usage(raw) == raw

    def test_empty_returns_empty(self):
        assert normalize_usage({}) == {}
        assert normalize_usage(None) == {}

    def test_claude_keys_take_priority_over_cursor(self):
        raw = {
            "input_tokens": 1,
            "inputTokens": 99,
        }
        assert normalize_usage(raw)["input_tokens"] == 1


class TestFormatUsage:
    def test_empty_usage_shows_not_available(self):
        assert "not available" in format_usage_line("Selection", {}, None)
        assert "not available" in format_usage_report("Selection", {}, None)

    def test_cost_none_omits_cost_line(self):
        usage = {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        }
        report = format_usage_report("Selection", usage, None)
        assert "cost=" not in report
        assert "$0.0000" not in report

    def test_footer_without_cost(self):
        footer = format_usage_footer(0.0, False)
        assert "not available" in footer
        assert "$0.0000" not in footer

    def test_footer_with_cost(self):
        footer = format_usage_footer(0.0213, True)
        assert footer.endswith("total cost: $0.0213")

    def test_usage_has_data_false_for_empty(self):
        assert not usage_has_data({})
        assert usage_has_data(
            {
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            }
        )

    def test_cursor_omits_cache_creation(self):
        usage = {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 50,
        }
        line = format_usage_line("Selection", usage, None, provider="cursor")
        report = format_usage_report("Selection", usage, None, "cursor")
        assert "cache_creation" not in line
        assert "cache_creation" not in report
        assert "cache_read=50" in line
        assert "cache_read=50" in report

    def test_non_cursor_includes_cache_creation(self):
        usage = {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 10,
            "cache_read_input_tokens": 50,
        }
        for provider in ("claude", "grok", None):
            line = format_usage_line("Selection", usage, None, provider)
            report = format_usage_report("Selection", usage, None, provider)
            assert "cache_creation=10" in line
            assert "cache_creation=10" in report
            assert "cache_read=50" in line
            assert "cache_read=50" in report

    def test_default_includes_cache_creation(self):
        usage = {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_creation_input_tokens": 3,
            "cache_read_input_tokens": 0,
        }
        line = format_usage_line("Selection", usage, None)
        report = format_usage_report("Selection", usage, None)
        assert "cache_creation=3" in line
        assert "cache_creation=3" in report

    def test_files_report_respects_provider_in_json(self, tmp_path):
        usage = {
            "input_tokens": 100,
            "output_tokens": 20,
            "cache_creation_input_tokens": 10,
            "cache_read_input_tokens": 50,
        }
        cursor_path = tmp_path / "cursor.json"
        claude_path = tmp_path / "claude.json"
        cursor_path.write_text(
            json.dumps(
                {
                    "label": "Selection",
                    "provider": "cursor",
                    "cost_usd": None,
                    "usage": usage,
                }
            ),
            encoding="utf-8",
        )
        claude_path.write_text(
            json.dumps(
                {
                    "label": "Summarize",
                    "provider": "claude",
                    "cost_usd": 0.01,
                    "usage": usage,
                }
            ),
            encoding="utf-8",
        )
        cursor_report = format_usage_files_report([str(cursor_path)])
        claude_report = format_usage_files_report([str(claude_path)])
        assert "cache_creation" not in cursor_report
        assert "cache_read=50" in cursor_report
        assert "cache_creation=10" in claude_report
        assert "cache_read=50" in claude_report


class TestUsageLabel:
    def test_select_returns_selection(self):
        assert usage_label("select") == "Selection"

    def test_summarize_with_suffix(self):
        assert usage_label("summarize", suffix="(retry)") == "Summarize (retry)"

    def test_invalid_role_raises(self):
        with pytest.raises(ValueError, match="role must be"):
            usage_label("invalid")
