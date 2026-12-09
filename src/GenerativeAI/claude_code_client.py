"""Cliente LLM via CLI do Claude Code (`claude -p`) — usa a assinatura logada no CLI.

Mesmo contrato informal dos outros clients do pipeline: ``invoke(messages) -> str`` e
``async_invoke(messages) -> str`` devolvem o texto cru da resposta (JSON, na triagem).

Comando (modo enxuto, sem ferramentas, MCP, settings, skills nem sessão salva):

    claude -p --model <M> [--effort <E>] --output-format json \\
           --tools "" --strict-mcp-config --setting-sources "" \\
           --no-session-persistence --disable-slash-commands --no-chrome \\
           --system-prompt <prompt curto>

O prompt entra por **stdin**. O processo roda numa pasta vazia, para o CLI não carregar o
``CLAUDE.md``/``AGENTS.md`` do repositório em cada voto.

Autenticação: a do CLI (login da assinatura). ``ANTHROPIC_API_KEY`` e
``ANTHROPIC_AUTH_TOKEN`` são retirados do ambiente do subprocesso, para o voto não ser
cobrado na API por acidente quando ``config/.env`` tiver uma chave.

Funciona em Windows e POSIX: o timeout mata a árvore de processos com ``taskkill /T``
(Windows) ou ``killpg`` (POSIX).
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
import subprocess
import tempfile
from typing import Dict, List, Optional

DEFAULT_SYSTEM_PROMPT = (
    "You are a screening assistant for a systematic literature review. "
    "Follow the user's instructions exactly and answer only with the JSON they request."
)
VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_STRIPPED_ENV = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
_IS_WINDOWS = os.name == "nt"


def _kill_tree(pid: int) -> None:
    """Mata o processo e os filhos. Erros são ignorados (o processo pode já ter saído)."""
    if _IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


class ClaudeCodeClient:
    """Chamadas LLM pelo CLI ``claude -p`` em modo enxuto.

    Args:
        model: id do modelo (ex.: ``claude-sonnet-5-5``). Prefira o id completo a um alias
            (``sonnet``): o alias muda de modelo com o tempo e o nome vai para o arquivo de voto.
        effort: nível de esforço do CLI (low|medium|high|xhigh|max); ``None`` = default do CLI.
        timeout_seconds: timeout por chamada, limitado a 5..230 s (o full-text corta em 240 s).
        claude_bin: binário (default: env ``CLAUDE_BIN`` ou ``"claude"``).
        workdir: pasta de trabalho do subprocesso (default: pasta vazia no temp do sistema).
        system_prompt: prompt de sistema curto que substitui o do Claude Code.
        name: nome do client (vira pasta de votos).
    """

    def __init__(
        self,
        model: str,
        effort: Optional[str] = None,
        timeout_seconds: int = 200,
        claude_bin: Optional[str] = None,
        workdir: Optional[str] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        name: Optional[str] = None,
    ) -> None:
        if effort is not None and effort not in VALID_EFFORTS:
            raise ValueError(f"claude-code: effort '{effort}' inválido (use {', '.join(VALID_EFFORTS)})")
        self.model = model
        self.effort = effort
        self.timeout_seconds = max(5, min(int(timeout_seconds), 230))
        self.claude_bin = claude_bin or os.getenv("CLAUDE_BIN", "claude")
        self.workdir = workdir or os.path.join(tempfile.gettempdir(), "aneta-claude-code-cwd")
        self.system_prompt = system_prompt
        self.name = name or "claude-code"

    # ------------------------------------------------------------------ #

    def ensure_available(self) -> str:
        """Fail-fast: devolve o caminho do binário ou levanta se ele não está no PATH."""
        path = shutil.which(self.claude_bin)
        if path is None:
            raise Exception(
                f"claude-code: binário '{self.claude_bin}' não encontrado no PATH — "
                "instale o Claude Code ou ajuste CLAUDE_BIN"
            )
        os.makedirs(self.workdir, exist_ok=True)
        return path

    def _argv(self, binary: str) -> List[str]:
        argv = [binary, "-p", "--model", self.model]
        if self.effort:
            argv += ["--effort", self.effort]
        argv += [
            "--output-format", "json",
            "--tools", "",
            "--strict-mcp-config",
            "--setting-sources", "",
            "--no-session-persistence",
            "--disable-slash-commands",
            "--no-chrome",
            "--system-prompt", self.system_prompt,
        ]
        return argv

    @staticmethod
    def _env() -> Dict[str, str]:
        return {k: v for k, v in os.environ.items() if k not in _STRIPPED_ENV}

    @staticmethod
    def _prompt_from_messages(messages: List[Dict[str, str]]) -> str:
        return "\n\n".join(
            msg["content"] for msg in messages if msg.get("role") in ("user", "system")
        )

    @staticmethod
    def _check_result(stdout: str, stderr: str, returncode: Optional[int]) -> str:
        """Extrai ``result`` do JSON do CLI; levanta em erro, saída vazia ou JSON inválido."""
        text = (stdout or "").strip()
        tail = (stderr or "").strip()[-500:]
        if not text:
            raise Exception(f"claude-code retornou saída vazia (rc={returncode}): {tail or '(sem stderr)'}")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            raise Exception(f"claude-code: saída não é JSON (rc={returncode}): {text[:300]}")
        # Erro de API (ex.: limite do plano) nunca pode virar texto de voto: o pipeline grava
        # qualquer resposta não vazia como raw, e a retomada pularia o artigo.
        if (payload.get("is_error") or payload.get("api_error_status")
                or payload.get("subtype") not in (None, "success")):
            detail = payload.get("result") or payload.get("subtype") or tail or "(sem detalhe)"
            raise Exception(f"claude-code: erro do CLI (rc={returncode}): {str(detail)[:500]}")
        if returncode not in (None, 0):
            raise Exception(f"claude-code saiu com código {returncode}: {tail or '(sem stderr)'}")
        result = payload.get("result")
        if not isinstance(result, str) or not result.strip():
            raise Exception("claude-code: resposta sem texto em 'result'")
        if payload.get("stop_reason") == "max_tokens":
            raise Exception("claude-code: resposta cortada por limite de tokens (stop_reason=max_tokens)")
        return result.strip()

    # ------------------------------------------------------------------ #

    def invoke(self, messages: List[Dict[str, str]]) -> str:
        """Chamada síncrona."""
        binary = self.ensure_available()
        prompt = self._prompt_from_messages(messages)
        process = subprocess.Popen(
            self._argv(binary),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.workdir,
            env=self._env(),
            start_new_session=not _IS_WINDOWS,
        )
        try:
            stdout, stderr = process.communicate(input=prompt.encode("utf-8"), timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired:
            _kill_tree(process.pid)
            try:
                process.communicate(timeout=5)
            except (subprocess.TimeoutExpired, ValueError):
                process.kill()
            raise Exception(f"claude-code timeout após {self.timeout_seconds}s — processo morto")
        except BaseException:
            _kill_tree(process.pid)
            raise
        return self._check_result(
            stdout.decode("utf-8", errors="replace"),
            stderr.decode("utf-8", errors="replace"),
            process.returncode,
        )

    async def async_invoke(self, messages: List[Dict[str, str]]) -> str:
        """Chamada assíncrona cancelável (create_subprocess_exec + wait_for)."""
        binary = self.ensure_available()
        prompt = self._prompt_from_messages(messages)
        process = await asyncio.create_subprocess_exec(
            *self._argv(binary),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=self.workdir,
            env=self._env(),
            start_new_session=not _IS_WINDOWS,
        )
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                process.communicate(prompt.encode("utf-8")),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            _kill_tree(process.pid)
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except asyncio.TimeoutError:
                process.kill()
            raise Exception(f"claude-code timeout após {self.timeout_seconds}s — processo morto (async)")
        except asyncio.CancelledError:
            _kill_tree(process.pid)
            raise
        return self._check_result(
            (stdout_bytes or b"").decode("utf-8", errors="replace"),
            (stderr_bytes or b"").decode("utf-8", errors="replace"),
            process.returncode,
        )
