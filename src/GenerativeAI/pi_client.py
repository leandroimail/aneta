"""Cliente LLM via harness PI (CLI local `pi`) — o "pi-fast".

Contrato informal do pipeline (mesma interface dos clients OpenAI/Gemini/DeepSeek):
``invoke(messages) -> str`` (resposta crua; JSON no caso da triagem) e
``async_invoke(messages) -> str``. Aqui o ``async_invoke`` é implementado com
``asyncio.create_subprocess_exec`` + ``wait_for`` para ser de verdade cancelável —
o default da base (``asyncio.to_thread``) deixaria subprocesso órfão quando o
full-text corta o artigo em 240s.

Comando canônico (spike 2026-09-05, ver .drsd/pi-fast/task_list.md):

    pi -p --provider <P> --model <M> --thinking <T> \\
       --no-tools --no-session -ne -ns -np -nc

com o prompt entrando por **stdin** (testado com 450K chars — sem limite de argv).

Sem segredos: o pi usa a auth local de cada provider (codex/opencode-go/zai).
"""

from __future__ import annotations

import asyncio
import os
import shutil
import signal
import subprocess
from typing import Dict, List, Optional

PI_LEAN_FLAGS = ("-ne", "-ns", "-np", "-nc")

# Windows não tem grupos de processo POSIX (os.getpgid/os.killpg) nem SIGKILL: lá a árvore
# de processos é morta com `taskkill /T /F`, e o binário é resolvido pelo PATHEXT (pi.cmd).
_IS_WINDOWS = os.name == "nt"
_SIGKILL = getattr(signal, "SIGKILL", signal.SIGTERM)


def _pgrp_id(pid: int) -> Optional[int]:
    """pgid do processo, capturado ENQUANTO ele está vivo (evita TOCTOU de pid reusado)."""
    if not hasattr(os, "getpgid"):
        return None
    try:
        return os.getpgid(pid)
    except (ProcessLookupError, PermissionError):
        return None


def _signal_group(pgid: Optional[int], sig: int, pid: Optional[int] = None) -> None:
    """Sinaliza o grupo inteiro (CLIs agênticas spawnam helpers).

    No Windows, mata a árvore do ``pid`` com ``taskkill /T /F`` (o sinal é ignorado).
    """
    if _IS_WINDOWS:
        if pid is not None:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        return
    if pgid is None:
        return
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        pass


class PiClient:
    """Chamadas LLM via CLI pi em modo enxuto ("pi-fast").

    Args:
        provider: provider do pi (ex.: openai-codex, opencode-go, zai).
        model: modelo no provider (ex.: gpt-5.6-luna). Sem underscore.
        thinking: nível de thinking do pi (off|minimal|low|medium|high|xhigh|max).
        timeout_seconds: timeout por chamada (default 200s — abaixo do corte
            externo de 240s do full-text para o kill interno ganhar a corrida).
        pi_bin: binário do pi (default: env ``PI_BIN`` ou ``"pi"``).
    """

    def __init__(
        self,
        provider: str,
        model: str,
        thinking: str = "off",
        timeout_seconds: int = 200,
        pi_bin: Optional[str] = None,
        name: Optional[str] = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.thinking = thinking
        self.timeout_seconds = max(5, min(int(timeout_seconds), 230))
        self.pi_bin = pi_bin or os.getenv("PI_BIN", "pi")
        self.name = name or f"pi-{provider}"

    # ------------------------------------------------------------------ #

    def ensure_available(self) -> str:
        """Fail-fast: devolve o caminho do binário do pi ou levanta se não está no PATH.

        O caminho resolvido é o que vai no argv: no Windows o npm instala ``pi.cmd``, que o
        CreateProcess não acha pelo nome ``pi``.
        """
        path = shutil.which(self.pi_bin)
        if path is None:
            raise Exception(
                f"pi: binário '{self.pi_bin}' não encontrado no PATH — "
                "instale o pi ou ajuste PI_BIN"
            )
        return path

    def _argv(self, binary: Optional[str] = None) -> List[str]:
        return [
            binary or self.pi_bin,
            "-p",
            "--provider", self.provider,
            "--model", self.model,
            "--thinking", self.thinking,
            "--no-tools",
            "--no-session",
            *PI_LEAN_FLAGS,
        ]

    @staticmethod
    def _prompt_from_messages(messages: List[Dict[str, str]]) -> str:
        return "\n\n".join(
            msg["content"] for msg in messages if msg.get("role") in ("user", "system")
        )

    @staticmethod
    def _check_result(stdout: str, stderr: str, returncode: Optional[int], elapsed: float) -> str:
        if returncode not in (None, 0):
            tail = (stderr or "").strip()[-500:]
            raise Exception(f"pi saiu com código {returncode}: {tail or '(sem stderr)'}")
        if not (stdout or "").strip():
            raise Exception(f"pi retornou saída vazia (rc=0) após {elapsed:.1f}s")
        return stdout.strip()

    # ------------------------------------------------------------------ #

    def invoke(self, messages: List[Dict[str, str]]) -> str:
        """Chamada síncrona (usada via to_thread por quem precisa)."""
        binary = self.ensure_available()
        prompt = self._prompt_from_messages(messages)
        process = subprocess.Popen(
            self._argv(binary),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
        pgid = _pgrp_id(process.pid)
        try:
            stdout, stderr = process.communicate(input=prompt, timeout=self.timeout_seconds)
        except subprocess.TimeoutExpired:
            _signal_group(pgid, signal.SIGTERM, process.pid)
            try:
                process.communicate(timeout=5)
            except (subprocess.TimeoutExpired, ValueError):
                _signal_group(pgid, _SIGKILL, process.pid)
                if pgid is None:
                    process.kill()  # defesa: sem pgid, mata ao menos o filho direto
                try:
                    process.communicate(timeout=2)
                except (subprocess.TimeoutExpired, ValueError):
                    pass
            raise Exception(
                f"pi timeout após {self.timeout_seconds}s — grupo de processos morto"
            )
        except Exception:
            _signal_group(pgid, _SIGKILL, process.pid)
            raise
        return self._check_result(stdout, stderr, getattr(process, "returncode", None), self.timeout_seconds)

    # ------------------------------------------------------------------ #

    async def async_invoke(self, messages: List[Dict[str, str]]) -> str:
        """Chamada assíncrona CANCELÁVEL (create_subprocess_exec + wait_for)."""
        binary = self.ensure_available()
        prompt = self._prompt_from_messages(messages)
        process = await asyncio.create_subprocess_exec(
            *self._argv(binary),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        pgid = _pgrp_id(process.pid)
        started = asyncio.get_event_loop().time()
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                process.communicate(prompt.encode("utf-8")),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            _signal_group(pgid, signal.SIGTERM, process.pid)
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except asyncio.TimeoutError:
                _signal_group(pgid, _SIGKILL, process.pid)
                if pgid is None:
                    process.kill()
                await process.wait()
            elapsed = asyncio.get_event_loop().time() - started
            raise Exception(
                f"pi timeout após {self.timeout_seconds}s — grupo de processos morto (async, {elapsed:.1f}s)"
            )
        except asyncio.CancelledError:
            _signal_group(pgid, _SIGKILL, process.pid)
            raise
        stdout = (stdout_bytes or b"").decode("utf-8", errors="replace")
        stderr = (stderr_bytes or b"").decode("utf-8", errors="replace")
        return self._check_result(stdout, stderr, process.returncode, self.timeout_seconds)
