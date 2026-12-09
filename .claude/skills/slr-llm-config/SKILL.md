---
name: slr-llm-config
description: >
  Guides a human to configure the LLM voting panels for an Aneta systematic review — the
  LLM_CLIENTS_<GROUP> blocks in config/.env for the ABSTRACT and FULL_TEXT screening groups
  (which models vote, their providers, rate limits, and which env var holds each API key).
  Use when choosing or changing the LLMs used for screening, adding/removing a model from a
  voting panel, or wiring API keys. Never reads, prints, or commits API key values — keys
  stay in config/.env (gitignored) and are referenced by env-var name only.
compatibility: >
  Requires python3 with the repo's deps (multi_llm_config) to validate that groups load.
  Edits config/.env only after the human approves; never echoes secrets.
metadata:
  version: "1.0"
  project: aneta-slr
---

# SLR LLM Config (voting panels)

Authoring guide for the multi-LLM panels that vote during screening. Independent votes are
consolidated per DOI and turned into a decision by the inclusion clause
(see `slr-inclusion-criteria`).

## Security first

`config/.env` is **gitignored and holds API keys**. This skill:

- **Never** reads, prints, logs, or commits a key value.
- References keys only by **env-var name** via `LLM_{ID}_API_KEY_ENV` (e.g.
  `OPENAI_API_KEY`). The key value lives elsewhere in `config/.env`, set by the human.
- Confirms a key var is *present* (non-empty) without revealing it.

## Groups

| Group | Var | Used by |
|---|---|---|
| `ABSTRACT` | `LLM_CLIENTS_ABSTRACT` | abstract screening (cheaper models OK) |
| `FULL_TEXT` | `LLM_CLIENTS_FULL_TEXT` | full-text screening (large-context models) |

`LLM_CLIENTS_<GROUP>` is a comma-separated list of client ids; each id `X` is configured by
`LLM_X_*` vars (id normalized to upper-case, hyphens→underscores).

## Per-client variables

```env
LLM_CLIENTS_FULL_TEXT=deepseek_full,google_full,openai_full

LLM_DEEPSEEK_FULL_PROVIDER=deepseek          # openai | google | gemini | deepseek | claude-code
LLM_DEEPSEEK_FULL_MODEL=<id do modelo, definido pelo humano>
LLM_DEEPSEEK_FULL_API_KEY_ENV=DEEPSEEK_API_KEY   # name of the env var with the key
LLM_DEEPSEEK_FULL_BASE_URL=https://api.deepseek.com
LLM_DEEPSEEK_FULL_USE_JSON_SCHEMA=false
LLM_DEEPSEEK_FULL_RATE_LIMIT=3
LLM_OVERWRITE_FULL_TEXT=false                # false = resume (skip already-answered)
```

**Do not name or pick models in this skill.** The models are the human's choice and live in
the config: `config/.env` (`LLM_<ID>_MODEL`) and `config/pi_fast.yaml` (`model`). Read the
current panel with `validate_llm_groups.py`. To check that a pi model still exists, use
`pi --list-models` (needs a logged-in provider). Prefer 3 independent providers so a majority
vote is meaningful. For full text, pick large-context models and keep `RATE_LIMIT` modest
(prompts are big); `FULLTEXT_MAX_CHARS` in `.conf` bounds the text sent.

> Gotcha: `LLM_OVERWRITE_<GROUP>=true` disables resume — every run reprocesses all papers.
> Keep it `false` so interrupted screening resumes and fills only missing votes.

## Method

1. With the human, choose the panel per group (3 providers recommended) and the models.
2. Draft the `LLM_CLIENTS_<GROUP>` block(s). Reference each key by env-var name; do not
   paste keys. If a key var is missing, ask the human to add it to `config/.env` themselves.
3. Validate the groups load (no key values printed):
   ```bash
   PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
   "$PY" .agents/skills/slr-llm-config/scripts/validate_llm_groups.py ABSTRACT FULL_TEXT
   ```
   The validator also warns when `.data/OUTPUTS/raw_responses*/` holds vote folders of LLMs
   outside the panel. The consolidation counts every folder there, so after a panel change
   the human decides whether to archive the old folders or keep the old votes.
4. Present the draft block; the human edits `config/.env` and approves.
5. When the panel size changes, re-validate the inclusion clauses with
   `validate_filter.py --panel-size N` (skill `slr-inclusion-criteria`).

## Quality checklist

- [ ] Each group lists ≥2 (ideally 3) distinct providers.
- [ ] Every client has provider, model, and an `*_API_KEY_ENV` pointing to a present var.
- [ ] `LLM_OVERWRITE_<GROUP>=false` (resume enabled).
- [ ] Validator reports all clients resolved; **no key value was printed**.
- [ ] No warning about vote folders outside the panel, or the human chose to keep them.
- [ ] `config/.env` not staged for commit.

## Outputs

- Updated `config/.env` LLM blocks (human-approved; never committed).

## Clients pi-fast (harness PI, CLI local)

Além dos clients de API, os grupos podem incluir **clients pi**: cada chamada roda o
CLI `pi` local em modo enxuto (sem plugins/tools), usando a assinatura de coding-plan
do provider (openai-codex, opencode-go, zai) em vez de crédito de API.

- Configuração em **`config/pi_fast.yaml`** (providers/modelos/thinking/concorrência) —
  sem chaves; o pi usa a auth local de cada provider.
- Para ativar, cite os ids pi no roster do grupo (ex.:
  `LLM_CLIENTS_ABSTRACT=google-flash,pi-glm`). Com o roster vazio: single-LLM legado
  configurado vence (YAML pi ignorado, com aviso); sem legado, rodam os clients pi.
- Detalhes: `docs/tecnica/pi-fast.md`.

## Clients claude-code (CLI `claude -p`, assinatura do Claude Code)

O provider `claude-code` vota pelo CLI do Claude Code com o login da assinatura. Não usa
chave de API: o loader aceita o client sem `*_API_KEY`. Cada voto roda `claude -p` numa
pasta vazia, sem ferramentas, MCP, settings, skills nem sessão salva. O cliente está em
`src/GenerativeAI/claude_code_client.py`.

**O modelo é escolha do humano e vive só em `config/.env`.** Não proponha nem troque o
modelo por conta própria: leia o painel vigente com `validate_llm_groups.py` (imprime id,
provider e modelo de cada client, sem chaves) e use o que estiver lá.

Formato das variáveis (`<ID>` é o id do roster normalizado, ex.: `meu-claude` → `MEU_CLAUDE`):

```env
LLM_CLIENTS_ABSTRACT=<id>
LLM_CLIENTS_FULL_TEXT=<id>
LLM_<ID>_PROVIDER=claude-code
LLM_<ID>_MODEL=<id completo do modelo, definido pelo humano>
# Opcionais:
# LLM_<ID>_EFFORT=<low|medium|high|xhigh|max>  # default: o do CLI
# LLM_<ID>_MAX_CONCURRENT=4                     # processos simultâneos (default 4)
# LLM_<ID>_TIMEOUT_SECONDS=200                  # 5..230 s (default 200)
```

O mesmo id pode estar nos dois grupos: os votos ficam em `raw_responses/` e
`raw_responses_fulltext/`, separados.

- Use o id completo do modelo, não um alias: o alias muda de modelo com o tempo, e o modelo
  entra no nome do arquivo de voto.
- Id, `NAME` e modelo **sem underscore**: o loader descarta o client e avisa, porque o nome do
  arquivo de voto é casado por `response_(\d+)_([^_]+)_([^_]+)_raw\.txt`.
- Só os comandos assíncronos aceitam o provider (`--abstract_classifier_llm_one_on_one_async`,
  `--fulltext_classifier_llm_async`). Os classificadores síncronos recusam `claude-code`.
- O CLI precisa estar no PATH (`CLAUDE_BIN` muda o binário) e logado. `ANTHROPIC_API_KEY` e
  `ANTHROPIC_AUTH_TOKEN` são retirados do ambiente do subprocesso, para o voto não ir para a
  API por acidente.
- Os votos consomem o limite do plano. Quando o limite acaba, o CLI devolve erro, o cliente
  levanta exceção e o artigo fica sem arquivo de voto; a reexecução retoma só os que faltam
  (`LLM_OVERWRITE_*=false`).
- Com um único votante (`total_responses` = 1), os filtros de inclusão precisam exigir no
  máximo 1 voto (`validate_filter.py --panel-size 1`); com `>= 2` ou mais, nada é selecionado.
- Modelos Claude são da mesma família: para a maioria significar algo, combine com
  provedores independentes.
