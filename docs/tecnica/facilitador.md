# Facilitador agêntico (cross-IDE)

O repositório traz um **facilitador de IA** que conduz o pipeline do Aneta passo a passo
e, por padrão, **confirma cada passo com você**. Ele é compatível com **Antigravity**,
**Claude Code**, **OpenCode** e **OpenAI Codex**, a partir de um conjunto único de agentes
e skills.

Princípio central: o facilitador **nunca decide a metodologia**. Por padrão, ele **não roda
um passo sem o seu aval**. Se você delegar fases de forma explícita, ele roda essas fases
com as mesmas verificações, registra as evidências e as decisões relevantes e para na
primeira verificação que falhar. A metodologia é sua; os agentes apenas entrevistam,
rascunham, validam, executam e relatam.

---

## Como usar com agentes

Comece pelo **orquestrador** na IDE em uso:

- `/slr-orchestrator`, "start systematic review", "continue the review", `/status`.

Ele detecta a fase atual (reentrada/retomada), propõe o próximo passo, mostra o funil e
espera sua confirmação antes de rodar, exceto nas fases que você delegou. Você pode
ajustar, pular, refazer uma fase anterior ou parar a qualquer momento.

Se você não quiser usar agentes, execute `aneta.py` diretamente com o padrão descrito em
[como executar](../como-fazer/executar.md). O resultado é o mesmo pipeline; o facilitador
apenas adiciona detecção de fase, checkpoints humanos e execução assistida dos comandos.

---

## Agentes (fases do pipeline)

| Agente | Fase | Comandos Aneta |
|---|---|---|
| `slr-orchestrator` | coordenação ponta a ponta | despacha os demais |
| `slr-setup` | Fase 0 — configuração | autora configs + `protocol.md` |
| `slr-search` | Fase 1 — busca | `--search` → `--enrich_async` → `--selection` |
| `slr-abstract-screening` | Fase 2 — triagem por abstract | `--abstract_classifier_llm_one_on_one_async` → `--select_abstracts` |
| `slr-acquisition` | Fase 3 — aquisição | `--download_pdf_async` / `--download_pdf_assisted` → `--read_pdfs` |
| `slr-fulltext-screening` | Fase 4 — triagem por texto completo | `--fulltext_classifier_llm_async` → `--select_fulltext` |
| skill `slr-bibliometry` (rodada pelo orquestrador) | Fase 2.5 (opcional) e Fase 5 — bibliometria | `--bibliometry_async --stage post_abstract` / `--stage final` |
| `slr-reporting` | Fase 6 — relatório/entrega | `--pipeline_report` → `--export_final` |

Cada fase confirma com você antes de rodar e de novo antes de avançar, exceto as fases
que você delegou de forma explícita. Os checkpoints humanos (onde você decide) são:
configs/`protocol.md` após o setup; escopo após a busca, com a auditoria do filtro SQL;
selecionados vs rejeitados após cada triagem (gate antes de gastar com downloads);
bibliometria, quando executada; cobertura e Cloudflare após o download; funil + pasta de
entrega ao final.

---

## Skills

**Autoria da metodologia** (entrevistam, rascunham e validam — você aprova e salva):

| Skill | Autora |
|---|---|
| `slr-protocol` | `research_questions.yaml` + `protocol.md` |
| `slr-search-strategy` | `search_config.yaml` (bases, `search_string`, `filter_string`) |
| `slr-inclusion-criteria` | as cláusulas SQL de inclusão (abstract e full-text) |
| `slr-llm-config` | os painéis `LLM_CLIENTS_*` em `config/.env` |
| `slr-project-config` | os parâmetros operacionais do `.conf` |

**Execução e revisão:**

| Skill | Para quê |
|---|---|
| `aneta-runner` | resolve um interpretador funcional e roda `aneta.py` (ver abaixo) |
| `slr-status` | detecta a fase e resume o funil a partir de `.data/` (não roda nada caro) |
| `slr-decision-review` | resume o resultado de uma triagem para o checkpoint humano (limítrofes, poucos votos) |
| `slr-pdf-acquisition` | playbook de download, incluindo o modo assistido (Cloudflare) |
| `slr-bibliometry` | bibliometria após o abstract (Fase 2.5, opcional) e no corpus final (Fase 5) |
| `slr-orchestrator` | versão resumida da coordenação, em forma de skill (ex.: `/slr-orchestrator`); o roteiro completo, com o despacho dos agentes de fase, está no agente `slr-orchestrator` |

> O `aneta-runner` é a fonte única de verdade de **como** invocar `aneta.py` (resolve o
> interpretador + padrão de execução em background). Ver
> [como-fazer/executar.md](../como-fazer/executar.md).

---

## Layout cross-IDE

A fonte de verdade das regras é o `AGENTS.md`. A fonte das skills e dos agentes é a
pasta `.agents/`. Edite só essas fontes: o script `scripts/sync_harnesses.py` gera as
cópias de cada harness, e o teste `tests/test_harness_sync.py` falha se alguma cópia
divergir.

```
AGENTS.md                  regras canônicas (fonte única)
GEMINI.md                  cópia gerada do AGENTS.md
.agents/skills/            skills canônicas
.agents/agents/            agentes canônicos
.claude/skills/            cópia gerada de .agents/skills/
.claude/agents/            cópia gerada de .agents/agents/
.opencode/agents/          agentes gerados para o OpenCode (mode/permission)
.codex/agents/             agentes gerados para o OpenAI Codex (.toml)
scripts/sync_harnesses.py  gera as cópias; com --check, só verifica
```

O que cada harness carrega neste repositório:

| Harness | Regras | Skills | Agentes |
|---|---|---|---|
| Antigravity (IDE e CLI `agy`) | `AGENTS.md` e `GEMINI.md` | `.agents/skills/` | `.agents/agents/` |
| Claude Code | `AGENTS.md` (o repositório não tem `CLAUDE.md`) | `.claude/skills/` | `.claude/agents/` |
| OpenAI Codex | `AGENTS.md` | `.agents/skills/` | `.codex/agents/` |
| OpenCode | `AGENTS.md` | `.agents/skills/` e `.claude/skills/` (idênticas; vale `.agents/`) | `.opencode/agents/` |
| Gemini CLI (substituído pelo Antigravity CLI) | `GEMINI.md` | `.agents/skills/` | — |

Depois de editar o `AGENTS.md` ou qualquer arquivo em `.agents/`, gere as cópias:

```bash
PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
"$PY" scripts/sync_harnesses.py
```

---

## Iniciar uma revisão nova

Use a `slr-setup`: ela arquiva a revisão anterior em `.slr-archive/` e o guia a autorar
cada arquivo de configuração e o `protocol.md`. **Você** autora e aprova a metodologia; as
skills só entrevistam, rascunham e validam.
