"""
Camada de configuração para rodar MÚLTIPLOS LLMs por grupo de filtragem.

Inspirado no design do projeto `autometa` (src/llm.py), adaptado aos "grupos" do Aneta
(ABSTRACT, FULL_TEXT, SYSTEMATIC_REVIEW). Esta camada é apenas de CONFIGURAÇÃO: ela não
instancia clientes de LLM (cada módulo de classificação mantém suas próprias classes de
cliente) — ela só transforma variáveis de ambiente em uma lista de ``LLMClientConfig``.

Formato preferido no ``config/.env`` (exemplo para o grupo ABSTRACT):

    # Vazio  => usa o LLM único legado (LLM_*_ABSTRACT) — comportamento atual.
    # Definido => roda TODOS os LLMs da lista, salvando resultado independente por cliente.
    LLM_CLIENTS_ABSTRACT=openai-nano,gemini-flash

    LLM_OPENAI_NANO_PROVIDER=openai            # openai | gemini | deepseek
    LLM_OPENAI_NANO_MODEL=gpt-4.1-nano
    LLM_OPENAI_NANO_API_KEY_ENV=LLM_API_KEY_ABSTRACT   # nome da var que guarda a chave
    # ou LLM_OPENAI_NANO_API_KEY=sk-...                # chave inline (alternativa)
    LLM_OPENAI_NANO_RATE_LIMIT=200             # req/s (fallback: rate-limit do grupo)
    LLM_OPENAI_NANO_OVERWRITE=false

Se ``LLM_CLIENTS_<GROUP>`` (e o genérico ``LLM_CLIENTS``) estiverem ausentes, esta função
retorna exatamente UM config derivado das variáveis legadas ``LLM_*_<GROUP>`` — preservando
100% do comportamento single-LLM atual.

Segurança: nenhuma chave é hardcoded aqui; tudo vem de ``os.getenv``.
"""

import os
import re

import yaml
from dataclasses import dataclass
from typing import List, Optional, Union


@dataclass(frozen=True)
class LLMClientConfig:
    """Configuração de um alvo de execução de LLM."""

    id: str
    name: str
    provider: str  # openai | google | gemini | deepseek | pi | claude-code
    model_name: str
    api_key: str
    base_url: Optional[str] = None
    rate_limit: Optional[float] = None
    overwrite: bool = False
    is_reasoner: bool = False
    # --- campos exclusivos de clients pi (provider == "pi"); default None nos demais ---
    harness_provider: Optional[str] = None   # provider do pi (openai-codex, opencode-go, zai...)
    thinking: Optional[str] = None           # nível de thinking do pi (off|minimal|low|...)
    max_concurrent: Optional[int] = None     # subprocessos simultâneos (clamp 1..16)
    timeout_seconds: Optional[int] = None    # timeout por chamada do subprocesso pi
    # claude-code reaproveita thinking (= --effort do CLI), max_concurrent e timeout_seconds.


# Variáveis legadas de rate-limit por grupo (mantém compatibilidade com nomes atuais).
_GROUP_RATE_LIMIT_ENVS = {
    "ABSTRACT": ["LLM_SECOND_RATE_LIMITE_ABSTRACT", "LLM_RATE_LIMIT_ABSTRACT"],
    "FULL_TEXT": ["LLM_RATE_LIMIT_FULL_TEXT"],
    "SYSTEMATIC_REVIEW": ["LLM_RATE_LIMIT_SYSTEMATIC_REVIEW"],
}

# Modelos padrão por provedor (espelham os defaults das funções get_*_llm existentes).
_DEFAULT_MODELS = {
    "openai": "gpt-4.1-nano",
    "gemini": "gemini-2.0-flash-lite",
    "google": "gemini-2.0-flash-lite",
    "deepseek": "deepseek-chat",
    "claude-code": "claude-sonnet-5-5",
}

# Provedores que não usam chave de API: a autenticação é a do CLI local.
# - "claude-code": CLI `claude -p` com a assinatura logada (ver claude_code_client.py).
_KEYLESS_PROVIDERS = {"claude-code": "claude-local"}
_CLAUDE_CODE_DEFAULT_MAX_CONCURRENT = 4

# Base URLs padrão por provedor.
# - "google": endpoint OpenAI-compatível do Gemini (usado via cliente OpenAI).
_DEFAULT_BASE_URLS = {
    "deepseek": "https://api.deepseek.com/v1",
    "google": "https://generativelanguage.googleapis.com/v1beta/openai/",
}


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def _env_float(name: str) -> Optional[float]:
    value = os.getenv(name)
    if value is None or not value.strip():
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _normalize_client_id(value: str) -> str:
    """Converte um id de cliente no sufixo usado nas variáveis de ambiente.

    Ex.: ``openai-nano`` -> ``OPENAI_NANO`` (prefixo final ``LLM_OPENAI_NANO``).
    """
    return re.sub(r"[^A-Z0-9]+", "_", value.upper()).strip("_")


def _group_rate_limit(group: str) -> Optional[float]:
    env_names = list(_GROUP_RATE_LIMIT_ENVS.get(group.upper(), [f"LLM_RATE_LIMIT_{group.upper()}"]))
    # Fallback global (compat com config estilo autometa)
    env_names.append("LLM_REQUESTS_PER_SECOND")
    for env_name in env_names:
        value = _env_float(env_name)
        if value is not None:
            return value
    return None


def _resolve_api_key(env_prefix: str) -> Optional[str]:
    """Resolve a chave: ``{PREFIX}_API_KEY`` inline ou ``{PREFIX}_API_KEY_ENV`` (indireção)."""
    api_key = os.getenv(f"{env_prefix}_API_KEY")
    if api_key:
        return api_key
    api_key_env = os.getenv(f"{env_prefix}_API_KEY_ENV")
    if api_key_env:
        return os.getenv(api_key_env)
    return None


def _load_client_config_from_env(client_id: str, group: str) -> Optional[LLMClientConfig]:
    env_prefix = f"LLM_{_normalize_client_id(client_id)}"

    if not _env_bool(f"{env_prefix}_ENABLED", True):
        return None

    provider = os.getenv(f"{env_prefix}_PROVIDER", client_id).strip().lower()
    model_name = (
        os.getenv(f"{env_prefix}_MODEL")
        or os.getenv(f"{env_prefix}_MODEL_NAME")
        or _DEFAULT_MODELS.get(provider)
    )
    api_key = _resolve_api_key(env_prefix) or _KEYLESS_PROVIDERS.get(provider)

    if not api_key:
        print(f"[multi_llm] Ignorando cliente '{client_id}': API key não encontrada.")
        return None
    if not model_name:
        print(f"[multi_llm] Ignorando cliente '{client_id}': modelo não configurado.")
        return None

    rate_limit = _env_float(f"{env_prefix}_RATE_LIMIT")
    if rate_limit is None:
        rate_limit = _group_rate_limit(group)

    base_url = os.getenv(f"{env_prefix}_BASE_URL") or _DEFAULT_BASE_URLS.get(provider)
    name = os.getenv(f"{env_prefix}_NAME", client_id)

    extra = {}
    if provider == "claude-code":
        # name e model entram no nome do arquivo de voto, casado por
        # response_(\d+)_([^_]+)_([^_]+)_raw.txt (LLMUtilExcel.py): underscore quebra a consolidação.
        if "_" in name or "_" in model_name:
            print(f"[multi_llm] Ignorando cliente '{client_id}': name/model com underscore "
                  f"('{name}', '{model_name}') quebram a consolidação; use hífen.")
            return None
        effort = (os.getenv(f"{env_prefix}_EFFORT") or "").strip().lower() or None
        max_concurrent = _env_float(f"{env_prefix}_MAX_CONCURRENT")
        timeout = _env_float(f"{env_prefix}_TIMEOUT_SECONDS")
        extra = {
            "thinking": effort,
            "max_concurrent": int(max_concurrent) if max_concurrent else _CLAUDE_CODE_DEFAULT_MAX_CONCURRENT,
            "timeout_seconds": int(timeout) if timeout else None,
        }

    return LLMClientConfig(
        id=client_id,
        name=name,
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        rate_limit=rate_limit,
        overwrite=_env_bool(f"{env_prefix}_OVERWRITE", _env_bool(f"LLM_OVERWRITE_{group.upper()}", False)),
        is_reasoner=_env_bool(f"{env_prefix}_IS_REASONER", _env_bool(f"LLM_IS_REASONER_{group.upper()}", False)),
        **extra,
    )


def _legacy_single_config(group: str) -> List[LLMClientConfig]:
    """Constrói UM config a partir das variáveis legadas ``LLM_*_<GROUP>``.

    Mantém o comportamento single-LLM atual: ``name == LLM_API_TYPE_<GROUP>`` para que a
    pasta de saída continue sendo ``raw_responses/<llm_type>/`` (idêntico a hoje).
    """
    g = group.upper()
    llm_type = os.getenv(f"LLM_API_TYPE_{g}", "OpenAI")
    provider = llm_type.strip().lower()
    model_name = os.getenv(f"LLM_MODEL_{g}") or _DEFAULT_MODELS.get(provider)
    api_key = os.getenv(f"LLM_API_KEY_{g}") or os.getenv(os.getenv(f"LLM_API_KEY_ENV_{g}", "") or "")

    if not api_key or not model_name:
        return []

    base_url = os.getenv(f"LLM_API_URL_{g}") or ""
    base_url = base_url.strip() or _DEFAULT_BASE_URLS.get(provider)

    return [
        LLMClientConfig(
            id=llm_type,
            name=llm_type,
            provider=provider,
            model_name=model_name,
            api_key=api_key,
            base_url=base_url,
            rate_limit=_group_rate_limit(g),
            overwrite=_env_bool(f"LLM_OVERWRITE_{g}", False),
            is_reasoner=_env_bool(f"LLM_IS_REASONER_{g}", False),
        )
    ]


def load_llm_client_configs(
    group: str = "ABSTRACT",
    selected: Optional[Union[str, List[str]]] = None,
) -> List[LLMClientConfig]:
    """Carrega a lista de LLMs configurados para um grupo.

    Lê ``LLM_CLIENTS_<GROUP>`` (ou o genérico ``LLM_CLIENTS``). Se ambos estiverem vazios,
    cai no fallback legado single-LLM (``LLM_*_<GROUP>``).

    Args:
        group: nome do grupo (ex.: "ABSTRACT", "FULL_TEXT", "SYSTEMATIC_REVIEW").
        selected: filtra um subconjunto (string CSV ou lista). Cada item casa com o
            ``id``, o ``name`` OU o ``model_name`` do cliente (case-insensitive), permitindo
            selecionar um único LLM pelo nome do modelo (ex.: "gpt-5.4-nano").

    Returns:
        Lista de ``LLMClientConfig`` (clientes sem chave/modelo são descartados).
    """
    g = group.upper()

    if isinstance(selected, str) and selected:
        selected_ids = {item.strip().lower() for item in selected.split(",") if item.strip()}
    elif isinstance(selected, list):
        selected_ids = {item.strip().lower() for item in selected if item.strip()}
    else:
        selected_ids = set()

    raw_list = os.getenv(f"LLM_CLIENTS_{g}") or os.getenv("LLM_CLIENTS", "")
    client_ids = [item.strip() for item in raw_list.split(",") if item.strip()]

    # Clients pi-fast (harness PI via CLI local) vêm de config/pi_fast.yaml.
    # O roster env pode citar o id/name de um client pi (ex.: LLM_CLIENTS_ABSTRACT=pi-glm)
    # misturado com clients de API — a composição é livre.
    try:
        from src.GenerativeAI.pi_config import load_pi_client_specs
        pi_specs = load_pi_client_specs(group=g)
    except (ValueError, TypeError, OSError, AttributeError) as error:
        print(f"[pi_fast] ✗ YAML de clients pi inválido — clients pi ignorados: {error}")
        pi_specs = []
    except yaml.YAMLError as error:
        print(f"[pi_fast] ✗ YAML de clients pi com sintaxe inválida — clients pi ignorados: {error}")
        pi_specs = []

    pi_by_token = {}
    for spec in pi_specs:
        pi_by_token[spec.id.lower()] = spec
        if spec.name.lower() != spec.id.lower():
            pi_by_token[spec.name.lower()] = spec

    def _pi_config(spec):
        return LLMClientConfig(
            id=spec.id,
            name=spec.name,
            provider="pi",
            model_name=spec.model,
            api_key="pi-local",  # sem segredo: a auth é a do provider no CLI local
            base_url=None,
            rate_limit=spec.rate_limit,
            overwrite=spec.overwrite,
            is_reasoner=False,
            harness_provider=spec.provider,
            thinking=spec.thinking,
            max_concurrent=spec.max_concurrent,
            timeout_seconds=spec.timeout_seconds,
        )

    configs = []
    seen_ids = set()
    if client_ids:
        for client_id in client_ids:
            spec = pi_by_token.get(client_id.lower())
            if spec is not None:
                if spec.id in seen_ids:
                    continue
                seen_ids.add(spec.id)
                # Colisão: mesmo id configurado como client pi E como client de API no env
                env_prefix = "LLM_" + re.sub(r"[^A-Z0-9]+", "_", client_id.upper()).strip("_")
                if (os.getenv(f"{env_prefix}_PROVIDER") or os.getenv(f"{env_prefix}_MODEL")
                        or os.getenv(f"{env_prefix}_MODEL_NAME")):
                    print(f"[multi_llm] aviso: id '{client_id}' existe como client pi E como "
                          "client de API no env — o PI será usado (renomeie se não for intencional)")
                configs.append(_pi_config(spec))
                continue
            config = _load_client_config_from_env(client_id, g)
            if config:
                if config.id in seen_ids:
                    continue  # id repetido no roster = voto/custo duplicado
                seen_ids.add(config.id)
                configs.append(config)
    else:
        # Roster vazio: fonte única de verdade é o PRÓPRIO builder legado — se ele
        # produz um client (modelo + chave resolvíveis), o legacy tem prioridade e o
        # YAML pi é ignorado com aviso; sem legacy, os clients pi do YAML assumem.
        legacy = _legacy_single_config(g)
        if legacy:
            if pi_specs:
                print(f"[pi_fast] grupo {g}: roster vazio e single-LLM legado configurado — "
                      f"usando o legado (YAML pi ignorado; cite os ids pi em LLM_CLIENTS_{g} "
                      "para usá-los)")
            configs = legacy
        elif pi_specs:
            print(f"[pi_fast] grupo {g}: roster env vazio — usando apenas os clients pi do YAML")
            for spec in pi_specs:
                seen_ids.add(spec.id)
                configs.append(_pi_config(spec))
        else:
            configs = legacy

    # Filtra por id, name OU model_name (permite selecionar 1 LLM pelo modelo);
    # avisa quando um token casa mais de um client (ex.: mesmo model em API e pi).
    if selected_ids:
        filtered = []
        match_count = {}
        for config in configs:
            hits = selected_ids & {config.id.lower(), config.name.lower(), config.model_name.lower()}
            for token in hits:
                match_count[token] = match_count.get(token, 0) + 1
            if hits:
                filtered.append(config)
        for token, count in match_count.items():
            if count > 1:
                print(f"[multi_llm] aviso: seleção '{token}' casou {count} clients — "
                      "use o id para selecionar apenas um")
        configs = filtered
    return configs
