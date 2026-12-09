"""Testes do provider claude-code (CLI `claude -p`).

Offline: o subprocesso é substituído por fakes. O teste ao vivo fica fora da suíte
(depende do login do CLI e consome a cota da assinatura).
"""

import asyncio
import json
import os
import subprocess

import pytest

from src.GenerativeAI import claude_code_client as ccc
from src.GenerativeAI.claude_code_client import ClaudeCodeClient
from src.GenerativeAI.multi_llm_config import load_llm_client_configs


@pytest.fixture(autouse=True)
def _clean_llm_env(monkeypatch):
    for key in list(os.environ):
        if key.startswith("LLM_"):
            monkeypatch.delenv(key, raising=False)
    yield


def _ok_payload(result='{"ok": "yes"}', **extra):
    payload = {"type": "result", "subtype": "success", "is_error": False,
               "result": result, "stop_reason": "end_turn"}
    payload.update(extra)
    return json.dumps(payload)


# =============================================================================
# Loader (multi_llm_config)
# =============================================================================

def test_loader_claude_code_sem_chave(monkeypatch):
    monkeypatch.setenv("LLM_CLIENTS_ABSTRACT", "claude-sonnet")
    monkeypatch.setenv("LLM_CLAUDE_SONNET_PROVIDER", "claude-code")
    monkeypatch.setenv("LLM_CLAUDE_SONNET_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("LLM_CLAUDE_SONNET_EFFORT", "LOW")
    monkeypatch.setenv("LLM_CLAUDE_SONNET_TIMEOUT_SECONDS", "120")

    [cfg] = load_llm_client_configs("ABSTRACT")

    assert cfg.provider == "claude-code"
    assert cfg.model_name == "claude-sonnet-5-5"
    assert cfg.api_key == "claude-local"
    assert cfg.thinking == "low"
    assert cfg.timeout_seconds == 120
    assert cfg.max_concurrent == 4  # default do provider


def test_loader_claude_code_concorrencia(monkeypatch):
    monkeypatch.setenv("LLM_CLIENTS_FULL_TEXT", "claude-full")
    monkeypatch.setenv("LLM_CLAUDE_FULL_PROVIDER", "claude-code")
    monkeypatch.setenv("LLM_CLAUDE_FULL_MODEL", "modelo-do-config")
    monkeypatch.setenv("LLM_CLAUDE_FULL_MAX_CONCURRENT", "2")

    [cfg] = load_llm_client_configs("FULL_TEXT")

    assert cfg.model_name == "modelo-do-config"
    assert cfg.max_concurrent == 2
    assert cfg.thinking is None


def test_loader_claude_code_sem_modelo_no_config_descarta(monkeypatch, capsys):
    """O modelo vem só do config: sem LLM_<ID>_MODEL, o client é descartado."""
    monkeypatch.setenv("LLM_CLIENTS_ABSTRACT", "claude-x")
    monkeypatch.setenv("LLM_CLAUDE_X_PROVIDER", "claude-code")

    assert load_llm_client_configs("ABSTRACT") == []
    assert "modelo não configurado" in capsys.readouterr().out


def test_loader_rejeita_underscore_no_nome(monkeypatch, capsys):
    monkeypatch.setenv("LLM_CLIENTS_ABSTRACT", "claude_x")
    monkeypatch.setenv("LLM_CLAUDE_X_PROVIDER", "claude-code")
    monkeypatch.setenv("LLM_CLAUDE_X_MODEL", "modelo-do-config")

    assert load_llm_client_configs("ABSTRACT") == []
    assert "underscore" in capsys.readouterr().out


def test_outros_providers_continuam_exigindo_chave(monkeypatch):
    monkeypatch.setenv("LLM_CLIENTS_ABSTRACT", "openai-nano")
    monkeypatch.setenv("LLM_OPENAI_NANO_PROVIDER", "openai")
    monkeypatch.setenv("LLM_OPENAI_NANO_MODEL", "gpt-4.1-nano")

    assert load_llm_client_configs("ABSTRACT") == []


def test_build_client_from_config(monkeypatch):
    from src.GenerativeAI.LLMSelectPapersByAbstractOneOnOneAsync import _build_client_from_config

    monkeypatch.setenv("LLM_CLIENTS_ABSTRACT", "claude-haiku")
    monkeypatch.setenv("LLM_CLAUDE_HAIKU_PROVIDER", "claude-code")
    monkeypatch.setenv("LLM_CLAUDE_HAIKU_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("LLM_CLAUDE_HAIKU_EFFORT", "medium")
    [cfg] = load_llm_client_configs("ABSTRACT")

    client = _build_client_from_config(cfg)

    assert isinstance(client, ClaudeCodeClient)
    assert client.model == "claude-haiku-5-5"
    assert client.effort == "medium"
    assert client.name == "claude-haiku"


# =============================================================================
# Cliente
# =============================================================================

def test_argv_modo_enxuto():
    client = ClaudeCodeClient(model="claude-sonnet-5-5", effort="low")
    argv = client._argv("claude")

    assert argv[:4] == ["claude", "-p", "--model", "claude-sonnet-5-5"]
    assert argv[argv.index("--effort") + 1] == "low"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    for flag in ("--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"):
        assert flag in argv


def test_effort_invalido():
    with pytest.raises(ValueError):
        ClaudeCodeClient(model="m", effort="turbo")


def test_timeout_limitado():
    assert ClaudeCodeClient(model="m", timeout_seconds=999).timeout_seconds == 230
    assert ClaudeCodeClient(model="m", timeout_seconds=1).timeout_seconds == 5


def test_env_remove_chaves_da_api(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "tok")
    env = ClaudeCodeClient._env()
    assert "ANTHROPIC_API_KEY" not in env
    assert "ANTHROPIC_AUTH_TOKEN" not in env


@pytest.mark.parametrize("stdout, msg", [
    ("", "saída vazia"),
    ("não é json", "não é JSON"),
    (json.dumps({"is_error": True, "subtype": "success", "result": "usage limit reached"}), "usage limit"),
    (json.dumps({"is_error": False, "subtype": "error_max_turns", "result": None}), "error_max_turns"),
    (_ok_payload(result="Usage limit reached", api_error_status=429), "Usage limit"),
    (_ok_payload(result="   "), "sem texto"),
    (_ok_payload(stop_reason="max_tokens"), "max_tokens"),
])
def test_check_result_erros(stdout, msg):
    with pytest.raises(Exception, match=msg):
        ClaudeCodeClient._check_result(stdout, "", 0)


def test_check_result_rc_nao_zero_com_json_ok():
    with pytest.raises(Exception, match="código 1"):
        ClaudeCodeClient._check_result(_ok_payload(), "boom", 1)


def test_check_result_ok():
    assert ClaudeCodeClient._check_result(_ok_payload(' {"a": 1} '), "", 0) == '{"a": 1}'


class _FakePopen:
    last = None

    def __init__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        self.pid, self.returncode, self.stdin_data = 4242, 0, None
        _FakePopen.last = self

    def communicate(self, input=None, timeout=None):
        self.stdin_data = input
        return _ok_payload().encode(), b""


def _patch_binary(monkeypatch, tmp_path):
    monkeypatch.setattr(ccc.shutil, "which", lambda b: "/fake/claude")
    return ClaudeCodeClient(model="claude-sonnet-5-5", workdir=str(tmp_path / "cwd"))


def test_invoke_usa_stdin_e_pasta_vazia(monkeypatch, tmp_path):
    client = _patch_binary(monkeypatch, tmp_path)
    monkeypatch.setattr(ccc.subprocess, "Popen", _FakePopen)

    out = client.invoke([{"role": "system", "content": "S"}, {"role": "user", "content": "U ç"}])

    assert out == '{"ok": "yes"}'
    assert _FakePopen.last.stdin_data == "S\n\nU ç".encode("utf-8")
    assert _FakePopen.last.kwargs["cwd"] == str(tmp_path / "cwd")
    assert os.path.isdir(tmp_path / "cwd")


def test_invoke_timeout_mata_arvore(monkeypatch, tmp_path):
    client = _patch_binary(monkeypatch, tmp_path)
    killed = []

    class _Slow(_FakePopen):
        calls = 0

        def communicate(self, input=None, timeout=None):
            _Slow.calls += 1
            if _Slow.calls == 1:
                raise subprocess.TimeoutExpired("claude", timeout)
            return b"", b""

    monkeypatch.setattr(ccc.subprocess, "Popen", _Slow)
    monkeypatch.setattr(ccc, "_kill_tree", lambda pid: killed.append(pid))

    with pytest.raises(Exception, match="timeout"):
        client.invoke([{"role": "user", "content": "x"}])
    assert killed == [4242]


def test_binario_ausente(monkeypatch):
    monkeypatch.setattr(ccc.shutil, "which", lambda b: None)
    with pytest.raises(Exception, match="não encontrado"):
        ClaudeCodeClient(model="m").invoke([{"role": "user", "content": "x"}])


class _FakeAsyncProcess:
    def __init__(self, delay=0.0):
        self.pid, self.returncode, self.delay = 99, 0, delay

    async def communicate(self, data):
        await asyncio.sleep(self.delay)
        return _ok_payload().encode(), b""

    async def wait(self):
        return 0

    def kill(self):
        pass


def test_async_invoke_ok(monkeypatch, tmp_path):
    client = _patch_binary(monkeypatch, tmp_path)

    async def fake_exec(*argv, **kwargs):
        return _FakeAsyncProcess()

    monkeypatch.setattr(ccc.asyncio, "create_subprocess_exec", fake_exec)
    assert asyncio.run(client.async_invoke([{"role": "user", "content": "x"}])) == '{"ok": "yes"}'


def test_async_invoke_timeout_mata_arvore(monkeypatch, tmp_path):
    client = _patch_binary(monkeypatch, tmp_path)
    client.timeout_seconds = 0.05
    killed = []

    async def fake_exec(*argv, **kwargs):
        return _FakeAsyncProcess(delay=5)

    monkeypatch.setattr(ccc.asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setattr(ccc, "_kill_tree", lambda pid: killed.append(pid))

    with pytest.raises(Exception, match="timeout"):
        asyncio.run(client.async_invoke([{"role": "user", "content": "x"}]))
    assert killed == [99]
