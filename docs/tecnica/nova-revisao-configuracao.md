# Nova Revisão Sistemática: o que configurar

Guia de criação da configuração completa de uma nova SLR no padrão deste repositório
(Aneta + harness `pi-fast`). Descreve **todos** os arquivos que participam de uma revisão,
a ordem de autoria, os validadores que devem passar e as armadilhas que quebram a revisão
se ignoradas.

Complementa — não substitui — [configuracao.md](configuracao.md), que é o **catálogo** das
chaves. Este documento é o **procedimento**: o que escrever, em que ordem, como verificar.

---

## 1. Modelo mental

Três camadas, com papéis e ciclo de vida distintos:

| Camada | Onde vive | Versionado? | Muda a cada revisão? |
|---|---|---|---|
| **Metodologia** | `config/*.yaml` | sim | **sim** — o núcleo científico |
| **Operação** | `.conf` | sim | em parte (paths, limiares) |
| **Segredos + painéis** | `config/.env` | **não** (gitignored) | **sim** (roster de LLMs, chaves) |

Duas regras estruturais:

1. **Uma revisão por checkout.** `config/` e `.data/` são fixos. Uma revisão nova exige
   snapshot da anterior e reconfiguração — ver [§15](#15-isolamento-e-snapshot).
2. **A metodologia é humana.** Os agentes `slr-*` entrevistam, propõem rascunho e validam;
   o humano revisa, edita e aprova. Nenhum arquivo de metodologia é gravado sem aprovação
   explícita (`.agents/agents/slr-setup.md:68-72`).

### A cadeia completa: da pergunta ao SQL

Entender esta cadeia é o que permite configurar sem adivinhação. Cada arquivo alimenta o
próximo, e o nome das colunas no SQL de decisão é **derivado** das chaves do protocolo:

```
config/research_questions.yaml
   principal_research_question  ─┐
   arq1, arq2                    │
   sq1, sq2, sq3                 ├─→ {{questions}} {{supporting_questions}}
   ac1, ac2, ac3                 ├─→ {{accepted_criteria}}
   rc1..rc4                      ─┘→ {{rejection_criteria}}
                    ↓ injetados nos prompts
        src/GenerativeAI/abstract_base_prompts_one_on_one.yaml
        config/fulltext_base_prompts.yaml
                    ↓ votos yes/no por artigo
        .data/OUTPUTS/raw_responses/<cliente>/response_*_raw.txt
                    ↓ consolidação por `_response_id` (posição `response_N`; o DOI é só campo carregado)
        combined_responses_consolidated.json
          → is_relevant_yes_percent, principal_research_question_yes_percent,
            ac1_yes_percent, rc1_yes_percent, <campo>_total_count, total_responses
                    ↓ config/filter_accept_results_llm.yaml  ← a cláusula SQL
        .data/OUTPUTS/processed_responses/relevant_papers.json
        .data/OUTPUTS/relevant_abstract_papers.bib
```

O nome da coluna no SQL é `<campo>_yes_percent`. Como `principal_research_question`
(validado em `LLMSelectPapersByAbstractOneOnOneAsync.py:100-102`) e `is_relevant`
(`:88`) são chaves **fixas** do código, encontrar
`principal_research_question_yes_percent` no filtro não é coincidência: é obrigatório.
Já `ac1`/`rc2`/`sq3` só viram coluna se existirem no YAML do protocolo.

---

## 2. Ordem de autoria

Sete passos. Cada um produz um arquivo e tem um validador. Não pule validadores: eles
pegam o tipo de erro que só aparece no meio da triagem (painel incompatível com o limiar,
SQL que não parseia, protocolo sem chave obrigatória).

```bash
# Uma vez, na raiz do repo (Python 3.12.7+; no Windows, se o padrão for 3.14, defina `ANETA_PYTHON` com o caminho de um 3.12):
PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"
```

| # | Artefato | Skill | Validador |
|---|---|---|---|
| 1 | `config/research_questions.yaml` + `protocol.md` | `slr-protocol` | `validate_protocol.py` |
| 2 | `config/search_config.yaml` | `slr-search-strategy` | `validate_search.py` |
| 3 | `config/filter_accept_results_llm.yaml` e `…_fulltext.yaml` | `slr-inclusion-criteria` | `validate_filter.py --panel-size N` |
| 4 | `config/.env` (roster + chaves) | `slr-llm-config` | `validate_llm_groups.py` |
| 5 | `config/general_config.yaml` | `slr-project-config` | revisão manual |
| 6 | `.conf` | `slr-project-config` | revisão manual |
| 7 | `config/pi_fast.yaml` (só se usar clients `pi`) | `slr-llm-config` | `validate_llm_groups.py` |

> A ordem importa em um ponto: o passo 3 depende do **tamanho do painel** definido no passo 4.
> Na prática, defina o roster de LLMs (passo 4) antes de fixar os limiares (passo 3), ou
> rode `validate_llm_groups.py` para descobrir o tamanho do painel e então ajustar a cláusula.

---

## 3. `config/research_questions.yaml` — o núcleo científico

Define **todas** as perguntas e critérios que a triagem vai avaliar. É o único arquivo que
define a metodologia em si.

```yaml
principal_research_question: >
  <pergunta principal, única e respondível>

additional_research_questions:
  arq1: >
    <ângulo distinto>
  arq2: >
    <ângulo distinto>

supporting_questions:
  sq1: >
    <sub-pergunta; pode ter classes ("CLASS 1 | CLASS 2 | NOT CLASSIFIED")>

rejection_criteria:
  rc1: >
    <exclusão operacional e decidível>
  rc2: >
    <exclusão operacional e decidível>

accepted_criteria:
  ac1: >
    <inclusão operacional e decidível>
  ac2: >
    <inclusão operacional e decidível>
```

### Regras

- **Chaves**: `arq*`, `sq*`, `ac*`, `rc*` — o validador rejeita qualquer outra forma
  (`validate_protocol.py:58`). `accepted_criteria` e `rejection_criteria` são obrigatórias
  e não podem estar vazias (`validate_protocol.py:40-56`).
- **`principal_research_question` é uma string solta**, não um mapa. É assim que o código a
  lê (`LLMUtils.py:178`, `LLMSelectPapersByFullTextAsync.py:80`).
- **Critérios precisam ser decidíveis.** Cada critério vira um voto yes/no por artigo. O
  validador só checa comprimento mínimo (15 caracteres, `validate_protocol.py:62-63`); a
  qualidade real é humana. Escreva "exclui sistemas de agente único" e não "não é muito
  relevante".
- **`supporting_questions` é a única seção que aceita resposta além de yes/no** — os prompts
  Vedam explicitamente qualquer outro valor em `research_questions`, `accepted_criteria`,
  `rejection_criteria` e `is_relevant` (`abstract_base_prompts_one_on_one.yaml:10-19`).
  Classes e "not sure" são permitidos **só** em `sq*`.
- **Contagem de criteria vs. tokens.** Em dúvida sobre o consumo de tokens no prompt: cada
  `ac*`/`rc*`/`sq*` vira uma entrada no JSON de resposta por artigo. Isso custa tokens
  lineares no corpus inteiro.

### `protocol.md`

Documento legível e citável (espírito PRISMA-P), gravado **junto** com o YAML. Deve conter:
título, data, framework metodológico, contexto/objetivo, PRQ/ARQ/SQ, critérios de
elegibilidade (AC/RC), fontes de informação (bases + chaves da busca), janela temporal,
estratégia de busca (a `search_string` + o `filter_string`), procedimento de seleção
(multi-LLM + limiares) e as regras de exclusão. O repositório mantém o da revisão atual em
`review_planning/protocol.md` como referência de estrutura.

### Validação

```bash
"$PY" .agents/skills/slr-protocol/scripts/validate_protocol.py config/research_questions.yaml
```

---

## 4. `config/search_config.yaml` — bases, query e filtro de escopo

Três blocos: quais bases consultar, a query, e o filtro SQL de escopo.

```yaml
arxiv: false
science_direct: true
spring_nature: true
web_of_science: true
ieee: true
scopus: true
acm: false          # sem API de busca — não habilite

search_string: >
  ("termo A" OR "variante A")
  AND ("termo B" OR "variante B")

filter_string: >
  (year >= 2021)
  AND (lower(title) LIKE '%termo A%' OR lower(abstract) LIKE '%termo A%')
```

### 4.1 Bases

| Flag | API | Chave em `config/.env` |
|---|---|---|
| `arxiv` | sim | nenhuma |
| `science_direct` | sim | `ELSEVIER_API_KEY` (lida em `science_direct/search_metadata.py:19`) |
| `spring_nature` | sim | `SPRINGER_API_KEY` |
| `web_of_science` | sim | `WEB_OF_SCIENCE_KEY` |
| `ieee` | sim | `IEEE_API_KEY` |
| `scopus` | sim | `ELSEVIER_API_KEY` (mesma do ScienceDirect) |
| `acm` | **não** | — (habilitar gera warning; `validate_search.py:110-111`) |

As chaves são lidas em `src/SeachDataBases/*/search.py` (ex.: `ieee/search.py:21`,
`scopus/search_get.py:16` (importado por `Search.py:10`), `spring_nature/search.py:15`, `web_of_science/search_start.py:19`).

### 4.2 `search_string` — a DSL do Aneta

A mesma string é traduzida para a sintaxe nativa de cada base (`query_language.translate`, chamada pelo módulo de cada base, ex.: `src/SeachDataBases/arxiv/search.py:13`; `src/Search.py:25-28` só lê e valida) **e**
injetada no prompt como `{{query}}` (`LLMUtils.py:208`, `LLMSelectPapersByFullTextAsync.py:76`).
O LLM vê a query usada — ela influencia o voto.

- Operadores `AND`, `OR`, `NOT` (case-insensitive); precedência `NOT > AND > OR`.
- Parênteses definem precedência.
- Frases com aspas; termos soltos sem aspas.
- `IN`: `"agents" IN ("LLM","GPT")` ≡ `"agents" AND ("LLM" OR "GPT")`.
- Wildcard `%` (estilo LIKE): `organi%`. Scopus/WoS/IEEE usam `*` (mín. 3 caracteres antes
  do `%`); **arXiv, ScienceDirect e Springer não suportam wildcard** — o `%` é removido com
  warning.

Referência da sintaxe por base: `src/SeachDataBases/API_QUERY_SYNTAX.md` e o parser em
`src/SeachDataBases/query_language.py`.

### 4.3 `filter_string` — o filtro de escopo (SQL DuckDB)

Cláusula `WHERE` aplicada por `--selection` ao corpus mesclado **antes** da deduplicação.
Não confunda com o filtro de votação (que é outro arquivo, outra tabela, outro estágio).

**Colunas disponíveis** (`src/Selection.py:457-479`):

`title`, `abstract`, `keywords`, `jcr`, `scimago`, `year` (int), `type_publication`,
`publication`, `issn` — mais `author`, `doi`, `base`, `ENTRYTYPE`.

> A coluna `base` **não vem do registro**: vem do **nome do arquivo `.bib`** de origem
> (`src/BibTex.py:102`, `dic["base"] = arq.split(".")[0]`). Renomear ou reempacotar os
> `.bib` muda essa coluna sem aviso — e os CSVs de resumo dependem dela.

Durante a consulta, só `keywords`, `abstract`, `title`, `jcr`, `scimago`, `publication` e `type_publication` viram minúsculas, e `year` vira int. `base`, `author` e `doi` mantêm a caixa
(`Selection.py:468-475`); a capitalização original é restaurada depois, exceto em `keywords`, que já vem minúscula de `standardize_bib` (`Selection.py:153`)
(`remove_old_columns`, `Selection.py:482-503`). Escreva o SQL contra os valores
**minúsculos** e use `lower(...)` quando quiser tolerar variação.

**Ano ausente vira `0`** (`Selection.py:475`): `year >= 2021` descarta em silêncio os registros sem ano. Se quiser mantê-los, escreva `(year = 0 OR year >= 2021)`. Um ano malformado de 4 ou mais caracteres, sem dígitos de ano, pode levantar exceção já em `pre_include` (`src/Selection.py:437`), antes do SQL.

**Pegadinhas de SQL:**

- `type_publication` **sempre existe**: vem de `ENTRYTYPE`, normalizado em `proceedings`, `article`, `book` ou `misc` (`Selection.py:89-101`, `:125-126`, `:473`). Filtre por esses valores, não pelos literais do BibTeX.
  Os `.bib` de origem não precisam ter esse campo.
- `filter_string` é lido de **caminho hardcoded** relativo ao CWD:
  `os.path.abspath("config/search_config.yaml")` (`Selection.py:513`). Rodar de fora da
  raiz do repo quebra.
- `filter_string` **ausente** → `KeyError` (`Selection.py:517`). `filter_string` **vazio**
  → a chave existe e o SQL fica `... WHERE` sem predicado: o erro é de *parser* do DuckDB,
  não `KeyError`. Evite os dois.
- Prefira `concat_ws(' ', title, abstract, keywords)` para tratar campos ausentes: muitas
  bases devolvem registros sem abstract ou keywords, e um grupo de palavras sobre `abstract`
  findo remove o registro.

**Semântica de ordem:** o `--selection` aplica, além do SQL, as listas de palavras nomeadas
no `.conf` (`PATH_INCLUDE_FILE`, `PATH_EXLUDE_FILE`, `PATH_EXLUDE_MANUAL_FILE`), as condições
`include`/`exclude` e regex de `config/Deprecated/DeprecatedConfigPythonFile/Config.py`, e a
deduplicação (`TYPE_DEDUPLICATION`, `default` ou `fuzzy`). Hoje tudo isso é no-op
(listas vazias, `condition_include` retorna `True`, `condition_exclude` retorna `False`) —
**mantenha assim** para que o SQL seja a única fonte de escopo, e o check de escopo
(reflete a decisão do validador) seja exato.

### 4.4 Auditoria de escopo (obrigatória antes da triagem)

Rode o SQL contra um snapshot BibTeX **enriquecido** e examine o que foi retido e removido:

> **Limite desta auditoria:** `validate_search.py` lê o `.bib` com `read_bibtex`, sem `join_bib`/`add_base` e sem `standardize_bib`. Assim, não existe a coluna `base`, `ENTRYTYPE` não é normalizado e `jcr`/`scimago` não são calculados. Um filtro que use essas colunas pode passar na auditoria e se comportar diferente no `--selection`. Além disso, a auditoria pula `loop_json` (`src/Config.py:104-112`): `publication` fica vazio (sem os aliases `journal`/`booktitle`), `keywords` não recebe a união de aliases nem a troca `,`→`;`, `year` não lê `date` e costuma virar 0, e os textos não são limpos de espaços. Um filtro em `base` dá erro de binder no DuckDB, não passa; `jcr`/`scimago` só existem se o enriquecimento já os gravou. Confira também a contagem de registros que o `--selection` produz de fato.

```bash
"$PY" .agents/skills/slr-search-strategy/scripts/validate_search.py config/search_config.yaml \
  --bib CAMINHO/DO/BIBTEX_ENRIQUECIDO --audit verificacao-filtro.csv
```

Registre: entradas, retidas, removidas, % de redução, o que aconteceu com positivos
conhecidos e com registros sem abstract. Se o filtro remove estudos relevantes além da
tolerância do protocolo, **alargue os grupos de termos e repita**. Um filtro estreito demais
perde estudos silenciosamente — é a ameaça mais séria à validade da SLR.

O validador também avisa se as listas de palavras do `.conf` não estiverem vazias (a auditoria
só roda o SQL, então não mostraria todas as remoções).

---

## 5. `config/filter_accept_results_llm*.yaml` — a cláusula de inclusão

Uma única chave `filter` por arquivo, com uma expressão SQL `WHERE` sobre o JSON
consolidado dos votos.

```yaml
filter: >
  ((is_relevant_yes_percent >= 65
  AND total_responses >= 4)
  AND
  (
    principal_research_question_yes_percent >= 65
    AND principal_research_question_total_count >= 4
  ))
```

Dois arquivos, mesma semântica de colunas, limiares independentes:

| Arquivo | Estágio | Entrada |
|---|---|---|
| `config/filter_accept_results_llm.yaml` | triagem por abstract | `OUTPUTS/processed_responses/combined_responses_consolidated.json` |
| `config/filter_accept_results_llm_fulltext.yaml` | triagem por texto completo | `OUTPUTS/processed_responses/combined_responses_fulltext_consolidated.json` |

### 5.1 Colunas disponíveis

Geradas por `consolidate_responses_by_doi` (`LLMUtilExcel.py:720-790`). Para cada campo de
resposta `<f>`:

`<f>_yes_count`, `<f>_no_count`, `<f>_other_count`, `<f>_total_count`,
`<f>_yes_percent`, `<f>_no_percent`, `<f>_other_percent`

Mais `total_responses`, `providers`, `models`, `id`, `doi`, `article_title`, `article_abstract`, `article_keywords`, `_response_id`, `_source_bibtex_id` e `text_sha256` (`LLMUtilExcel.py:713-726`). O agrupamento é por `_response_id` (`:709`), não por DOI.

### 5.2 A cláusula também gera a motivação

Não há texto fixo de justificativa no código: cada comparação `coluna OP número` da cláusula
vira `coluna=valor (OP limiar ✓/✗)` na planilha de decisão
(`FilterRelevantPapers.py:489`, `:528-557`). Editar a cláusula atualiza a motivação
automaticamente.

> **Limite:** a motivação lista cada predicado atômico com ✓/✗, sem considerar `AND`/`OR`. Num `OR`, um artigo selecionado pode mostrar ✗ em um dos ramos. A planilha explica os predicados, não a lógica da decisão.

Consequência prática: **escreva a cláusula de forma "flat"** (comparações atômicas com
número). Se usar função (`avg(...)`, `count(...)`), o reconhecedor de predicados não casa e a
planilha cai no fallback "(filtro: <cláusula>)" — perde-se a rastreabilidade por artigo.

### 5.3 O limiar tem que caber no painel

`total_responses` conta os votos de **todas** as subpastas** de
`.data/OUTPUTS/raw_responses/` (ou `raw_responses_fulltext/`), **incluindo pastas de LLMs que
saíram do painel** (`slr-inclusion-criteria/SKILL.md:60-66`).

Duas consequências:

- Com painel de 5, `total_responses >= 4` faz sentido. Com painel de 3, `>= 4` **nunca é
  verdadeiro** e nenhum artigo é selecionado — o validador pega isso:
  ```bash
  "$PY" .agents/skills/slr-llm-config/scripts/validate_llm_groups.py ABSTRACT FULL_TEXT
  "$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
    config/filter_accept_results_llm.yaml --panel-size N_ABSTRACT
  "$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
    config/filter_accept_results_llm_fulltext.yaml --panel-size N_FULL_TEXT
  ```
- Ao trocar o painel, as pastas de votos antigos ficam no diretório e contaminam a
  contagem. Arquive-as ou decida conscientemente mantê-las.

#### Caso registrado (não reproduzível neste checkout)

Este caso foi observado em um checkout com `.data/` e `config/.env` preenchidos. Num checkout limpo ele não se reproduz: use-o como ilustração do mecanismo, não como estado atual.

O desvio observado foi:

- `LLM_CLIENTS_ABSTRACT` resolve **3** clientes (`deepseek-chat`, `google-flash`,
  `openai-luna`); `LLM_CLIENTS_FULL_TEXT` resolve **3** ids **diferentes**
  (`deepseek-full`, `google-full`, `openai-full`).
- Mas `.data/OUTPUTS/raw_responses/` e `raw_responses_fulltext/` contêm **5** pastas cada
  (`google-flash`, `openai-luna`, `pi-deepseek`, `pi-glm`, `pi-minimax`): os votes dos
  clients `pi` são de um painel anterior e continuam contando.
- A cláusula vigente usa `total_responses >= 4`. Dimensionada pelo roster real (3), ela é
  **impossível**; dimensionada pelas pastas (5), ela passa:

```console
$ "$PY" .agents/skills/slr-llm-config/scripts/validate_llm_groups.py ABSTRACT FULL_TEXT
[ABSTRACT] 3 client(s) resolved (list): …
  (warn) .data/OUTPUTS/raw_responses holds votes from LLMs outside this panel: pi-deepseek,
         pi-glm, pi-minimax. …
[FULL_TEXT] 3 client(s) resolved (list): …

$ "$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
    config/filter_accept_results_llm.yaml --panel-size 3
FAIL: 2 issue(s) in config/filter_accept_results_llm.yaml
  - 'total_responses >= 4' needs 4 votes, but the panel has 3 voters; no paper can pass it.
  - 'principal_research_question_total_count >= 4' needs 4 votes, but the panel has 3 voters.

$ "$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
    config/filter_accept_results_llm.yaml --panel-size 5
PASS: config/filter_accept_results_llm.yaml clause looks valid.
```

O mecanismo: a consolidação faz `os.walk` sobre **todas** as subpastas de
`raw_responses*/` (`LLMUtilExcel.py:307`) e soma cada voto encontrado (`:754`). Não há
filtro por painel.

Ou seja: **o limiar atual só é alcançável graças a votos de LLMs que não estão no painel.**
Numa revisão nova, defina o roster, rode `validate_llm_groups.py`, e dimensione a cláusula
pelo número resolvido — não pelo número de pastas que sobraram no diretório.

> **Arquivar as pastas de votos basta** para tirá-los da contagem: o cache `final_json` só
> é consultado **por arquivo raw** dentro do `os.walk` (`LLMUtilExcel.py:351-352`). Sem o
> arquivo raw, o JSON cacheado não é visitado e o voto some do `total_responses`.

### 5.4 Regras de estilo

- **Denominador do percentual:** `<campo>_yes_percent` divide por `<campo>_total_count` (votos respondidos, incluindo `other`), não pelo tamanho do painel (`LLMUtilExcel.py:765-767`, `:786-790`). "65% = 4 de 5" só vale se os cinco responderem; uma abstenção muda o denominador.
- Guardas de mínimo de votos (`total_responses >= N` ou `<campo>_total_count >= N`) são
  obrigatórias por convenção — sem elas, um único voto decide o artigo. O validador emite
  **WARN**, não FAIL (`validate_filter.py:61-63`; o exit 1 ocorre só com `issues`,
  `:76-87`). Trate o WARN como falha até que você decida conscientemente o contrário.
- O `>=65` do exemplo é "maioria com margem": com 5 votadores, 65% exige 4 de 5.
  4/5 = 80% passa, 3/5 = 60% **não** passa. Se quiser maioria simples com 5, use `>= 60`.
  Escolha conscientemente e **documente no `protocol.md`**.
- Você pode exigir critérios específicos (`AND ac1_yes_percent >= 60`) ou vetar por
  exclusão (`AND rc3_yes_percent < 50`).

---

## 6. `config/.env` — segredos e painéis de votação

Nunca lido, impresso ou versionado. Referenciado **apenas por nome de variável**.

### 6.1 Chaves das bases

```env
IEEE_API_KEY=...
ELSEVIER_API_KEY=...        # ScienceDirect + Scopus
ELSEVIER_INSTTOKEN=...      # opcional: download institucional ScienceDirect
SPRINGER_API_KEY=...
WEB_OF_SCIENCE_KEY=...
OPENALEX_EMAIL=...
UNPAYWALL_EMAIL=...
MAX_SEARCH_RESULTS=...
```

Além das chaves de base, o runtime também lê (na bibliometria, não na busca):

| Variável | Onde | Papel |
|---|---|---|
| `OPENALEX_API_KEY` | `BibliometryAsync.py:178`, `Proceedings.py:33` | metadados OpenAlex na bibliometria |
| `CROSSREF_EMAIL` | `BibliometryAsync.py:93` | fallback do `mailto` do Crossref |

### 6.2 Painéis de LLM

Roster **CSV de ids**, não JSON:

```env
LLM_CLIENTS_ABSTRACT=openai-luna,google-flash,pi-glm
LLM_CLIENTS_FULL_TEXT=openai-full,google-full

LLM_OPENAI_LUNA_PROVIDER=openai
LLM_OPENAI_LUNA_MODEL=gpt-5.4-nano
LLM_OPENAI_LUNA_API_KEY_ENV=LLM_API_KEY_OPENAI    # nome da var, não a chave
LLM_OPENAI_LUNA_RATE_LIMIT=3

LLM_OVERWRITE_ABSTRACT=false      # false = retoma; true = reprocessa tudo
LLM_OVERWRITE_FULL_TEXT=false
```

> O README mostra `LLM_CLIENTS_ABSTRACT='[{...json...}]'` — **isso está desatualizado**.
> O loader faz `raw_list.split(",")` (`multi_llm_config.py:228`): JSON vira um id único
> inválido e o cliente é descartado.

Variáveis por cliente (`multi_llm_config.py:127-164`):
`LLM_<ID>_PROVIDER` (`openai` | `gemini` | `google` | `deepseek` | `pi` | `claude-code`),
`LLM_<ID>_MODEL` ou `LLM_<ID>_MODEL_NAME` (`:136`, alias), `LLM_<ID>_API_KEY` (inline,
alternativa) ou `LLM_<ID>_API_KEY_ENV` (indireção — prefira esta), `LLM_<ID>_BASE_URL`,
`LLM_<ID>_RATE_LIMIT`, `LLM_<ID>_NAME`, `LLM_<ID>_ENABLED`, `LLM_<ID>_OVERWRITE`,
`LLM_<ID>_IS_REASONER` — mais os flags de grupo `LLM_OVERWRITE_<GROUP>` e
`LLM_IS_REASONER_<GROUP>` (`:162-163`). O id é normalizado
(hífen → underscore, maiúsculas), então `openai-luna` → prefixo `LLM_OPENAI_LUNA`.

Lidas pelo código e ausentes desta lista: `LLM_CLIENTS` (fallback genérico, `multi_llm_config.py:227`); `LLM_API_URL_<GROUP>` (`:182`); `LLM_SECOND_RATE_LIMITE_ABSTRACT` (a grafia é a do código, `:59`); `LLM_API_BASE_URL` (`LLMSelectPapersByAbstract.py:242`, `LLMSelectPapersByAbstractOneOnOne.py:240`, `LLMSelectPapersByAbstractOneOnOneAsync.py:332`). Clients `pi` usam o `overwrite` do próprio YAML e ignoram `LLM_OVERWRITE_*`. `LLM_SECOND_RATE_LIMITE_ABSTRACT` também vale como rate limit do fallback do full-text (`LLMSelectPapersByFullTextAsync.py:227-229`).

O provider `claude-code` vota pelo CLI `claude -p` com o login da assinatura do Claude Code e
**não usa chave**: o loader aceita o client sem `*_API_KEY` (`multi_llm_config.py`,
`_KEYLESS_PROVIDERS`). Variáveis próprias: `LLM_<ID>_EFFORT` (`low`…`max`),
`LLM_<ID>_MAX_CONCURRENT` (default 4) e `LLM_<ID>_TIMEOUT_SECONDS` (5..230, default 200).
Id, `NAME` e modelo sem underscore, senão o client é descartado. Exemplo e regras em
`.agents/skills/slr-llm-config/SKILL.md`, seção "Clients claude-code".

### 6.3 Regras de precedência (importante e pouco óbvia)

Com `LLM_CLIENTS_<GRUPO>` **vazio** (`multi_llm_config.py:289-306`):

1. O **single-LLM legado** (`LLM_API_TYPE_<GROUP>`, `LLM_MODEL_<GROUP>`,
   `LLM_API_KEY_<GROUP>`) **tem prioridade** e o `config/pi_fast.yaml` é ignorado com aviso.
2. Sem legado, os clients `pi` do YAML assumem.
3. Sem ambos, nenhum client → a triagem levanta `ValueError`.

Ou seja: **se o roster do grupo não estiver vazio, para usar clients `pi` é obrigatório citar os ids nele.** Com roster vazio e sem legado, os clients `pi` de `config/pi_fast.yaml` rodam automaticamente (`multi_llm_config.py:300-304`).

### 6.4 Modelos

Prefira 3+ provedores independentes para que a maioria signifique algo. Para full-text,
modelos de contexto grande e `RATE_LIMIT` modesto (os prompts são grandes;
`FULLTEXT_MAX_CHARS` no `.conf` limita o texto). Nomes verificados:
`deepseek-v4-pro` / `deepseek-v4-flash`, `gemini-3.1-flash-lite`, `gpt-5.4-nano`.

### 6.5 Validação

```bash
"$PY" .agents/skills/slr-llm-config/scripts/validate_llm_groups.py ABSTRACT FULL_TEXT
```

O validador imprime nome, provider e modelo — **nunca o valor da chave**. Ele também
compara os ids *configurados* com os *resolvidos*: o loader **descarta** um cliente cuja
`*_API_KEY_ENV` não existe ou sem modelo (`multi_llm_config.py:141-146`) — e **imprime um
aviso** (`"[multi_llm] Ignorando cliente 'X': API key não encontrada."`). O validador
converte isso em **FAIL** explícito (`validate_llm_groups.py:85-89`, `"N configured
client(s) DROPPED"`). Ou seja: um cliente que não resolve é barulhento, não silencioso —
mas só se você rodar o validador. Ele também avisa sobre pastas de votos de LLMs fora do
painel.

---

## 7. `config/pi_fast.yaml` — clients do harness `pi` (opcional)

> Trecho ilustrativo. O arquivo real do repositório declara quatro clients (`pi-luna`, `pi-deepseek`, `pi-glm`, `pi-minimax`), todos em `ABSTRACT` e `FULL_TEXT`.

Triagem via CLI `pi` local, usando a assinatura do coding-plan de cada provider em vez de
crédito de API. **Sem chaves** — a autenticação é a do `pi` local.

```yaml
defaults:
  thinking: off
  timeout_seconds: 200     # teto real: 230 (o full-text corta em 240)
  max_concurrent: 4        # 1..16
  rate_limit: 30

clients:
  - id: pi-luna
    groups: [ABSTRACT, FULL_TEXT]
    provider: openai-codex
    model: gpt-5.6-luna
```

Regras rígidas (`src/GenerativeAI/pi_config.py`):

- `id` sem underscore — erro em `:104-106`.
- `model` sem underscore — erro em `:120-123`.
- `name` casa `^[A-Za-z0-9-]{1,31}$` (`_NAME_RE` em `:37`; checagem em `:110-113`) — vira
  nome de pasta em `raw_responses/<name>` e nome de arquivo casado pela regex
  `response_(\d+)_([^_]+)_([^_]+)_raw\.txt` (`LLMUtilExcel.py:324`).
- `groups` ⊆ `{ABSTRACT, FULL_TEXT}` (`PI_VALID_GROUPS` em `:34`; checagem em `:136-140`).
- Chave desconhecida no client → **erro** (`:93-97`). Chave desconhecida no topo → erro
  (`:204-207`); em `defaults` → erro (`:213-216`).
- O binário `pi` precisa estar no PATH (`PI_BIN`, default `pi`) — `pi_client.py:75`. **Instalação:** `npm install -g @earendil-works/pi-coding-agent` (o pacote `@mariozechner/pi-coding-agent` está depreciado). O `ensure_env.sh` instala sozinho quando `config/pi_fast.yaml` declara clients. A autenticação de cada provider é do próprio `pi`; confirme os modelos com `pi --list-models`.
- **Erros de YAML não derrubam a execução:** a exceção é capturada no loader (`src/GenerativeAI/multi_llm_config.py:233-241`), que imprime `[pi_fast] ✗ YAML de clients pi inválido — clients pi ignorados: …` (ou `… com sintaxe inválida …`, `multi_llm_config.py:237` e `:240`) e segue sem os clients pi. Verifique esse aviso no log antes de rodar.
- Arquivo ausente → feature **silenciosamente desligada** (`pi_config.py:197`, `return []`).
  `PI_FAST_CONFIG_PATH` apontando para arquivo inexistente → **levanta `ValueError`** (`pi_config.py:196`), mas o loader captura esse erro, como acima.

---

## 8. `config/general_config.yaml` — interruptores de pipeline

> **Leia antes de usar as tabelas abaixo:** a coluna "Valor atual" é o valor **do YAML
> vigente neste checkout**, não um default do código. No runtime, **chave ausente = OFF** nas chaves de enriquecimento e download (exceção: a bibliometria assíncrona tem defaults `True` em `BibliometryAsync.py:340`, `:457`, `:462`; declare cada chave em vez de confiar no default)
> (`config.get("enrich_bibtex_doi")`, `EnrichBibtexAsync.py:1078`;
> `config.get('enable_playwright_download', False)`, `DonwloadPapers.py:1401`). Ou seja,
> **omitir uma chave desliga a etapa sem aviso**. Escreva todas as chaves explicitamente no
> `general_config.yaml` da revisão nova, mesmo que o valor seja o de hoje.

### Enriquecimento (`--enrich_async`)

| Chave | Valor atual | Efeito quando `true` |
|---|---|---|
| `enrich_bibtex_doi` | `true` | preenche DOI faltante |
| `enrich_bibtex_abstract` | `true` | preenche abstract faltante |
| `enrich_bibtex_keywords` | `true` | preenche keywords faltante |
| `enrich_bibtex_jcr_scimago` | `true` | acrescenta JCR e SJR (exige `PATH_JCR` e `PATH_SCIMAGO`) |
| `enrich_arxiv` | `false` | enriquece também os registros arXiv |

**Mantenha as quatro primeiras em `true`.** O `filter_string` do `--selection` busca em
`abstract` e `keywords` — que o enriquecimento preenche. Sem enriquecimento, o filtro
remove registros que não têm abstract. E uma chave desligada **falha em silêncio**: a etapa
roda e reporta sucesso, com menos dados.

### Download (`--download_pdf*`)

Cascata: métodos grátis (Crossref/Unpaywall/OpenAlex) → Playwright (acesso institucional
por IP, ex.: VPN) → PyPaperBot (sci-hub, último recurso).

| Chave | Valor atual | Efeito |
|---|---|---|
| `enable_playwright_download` | `true` | passo de navegador (Chrome real via CDP, ou Playwright headless) |
| `enable_search_link_file_by_google_scholars` | `false` | busca link no Google Scholar para os que falharam |
| `enable_PyPaperBot_download` | `true` | PyPaperBot como último recurso |
| `enable_save_md_to_lost_papers` | `true` | salva a versão HTML/XML como Markdown dos sem PDF |

> Se a sua instituição não permite sci-hub, deixe `enable_PyPaperBot_download: false` e
> registre a decisão no `protocol.md`.
> O loader do download cai num dict mínimo em qualquer exceção de parse
> (`DonwloadPapers.py:580-585`) — cascata desliga **quase sem erro visível**: o loader imprime `Erro ao carregar configurações` (`DonwloadPapers.py:581`) e segue com um dict mínimo, em que `enable_playwright_download` e `enable_save_md_to_lost_papers` viram `False`.

### Bibliometria

`bibliometry_stage` (`post_abstract` | `final` | `both`), `bibliometry_using_openalex`,
`bibliometry_for_arxiv`, `bibliometry_generate_py_charts`, `bibliometry_generate_r_plots`.
`enable_bibliometry` **não é lida pelo código**.

> `bibliometry_using_scopus` **é** lida e implementada **no caminho assíncrono** — que é o
> que o pipeline usa (`BibliometryAsync.py:341` lê a chave; `fetch_metadata_from_scopus` em
> `:224-232`, chamada em `:295`, usa `ELSEVIER_API_KEY`). No caminho **síncrono**
> (`src/Bibliometry.py`) a leitura da chave está comentada e o flag é fixado em `False`
> (`:70-71`). O comentário "Not implemented yet" no `general_config.yaml:26` está
> desatualizado para o fluxo assíncrono.
>
> `bibliometry_generate_r_plots` **não exige R**: `src/BibliometryNative.py` é a
> reimplementação em Python dos plots, chamada por `BibliometryAsync.py:463-464`. Nenhum `.py` chama `src/Bibliometry/RunBibliometrix.r`. Instalar R à toa é trabalho desnecessário.

---

## 9. `.conf` — parâmetros operacionais

Formato `KEY=valor`, lido como variáveis de ambiente (`load_dotenv(".conf")` em
`aneta.py:42`, antes de `config/.env` — o `.conf` tem precedência).

### Chaves obrigatórias (sem default no código — ausência = `KeyError`)

O filtro de abstract exige, sem default (`FilterRelevantPapers.py:132-145`):
`PATH_DATA`, `BIB_FILE`, `FILTER_LLM_RESPONSES_ABSTRACT_PATH`,
`RELEVANT_ABSTRACT_PAPERS_OUTPUT`, `RELEVANT_ABSTRACT_PAPERS_BIBs_OUTPUT`,
`UNRELEVANT_ABSTRACT_PAPERS_OUTPUT`, `FILTER_LLM_CONFIG_PATH`.

O filtro de full-text tem default para tudo (`FilterRelevantPapers.py:1601-1612`).

### Tabela de caminhos

> **A coluna "Default" mistura valores do `.conf` com defaults do código.** Pela validação por código, `BIB_FILE` e `BIB_FILE_DOWNLOAD_PDF` têm default com ponto no código (`.OUTPUTS/select_bibs.bib`, `aneta.py:141` e `:73`), `PATH_JCR` e `PATH_SCIMAGO` defaultam para vazio (`src/Config.py:67` e `:70`), e `FILTER_LLM_CONFIG_PATH` não tem default (`src/FilterRelevantPapers.py:139`). `PATH_DATA` aparece acima como `.data`, que é o valor do `.conf`; o default do código é `Data` (`src/Search.py:18`, `src/Config.py:21`). Confirme o valor em uso antes de depender do default.

| Chave | Default | Papel |
|---|---|---|
| `PATH_DATA` | `.data` | raiz de todos os dados e saídas |
| `BIB_FILE` | `OUTPUTS/select_bibs.bib` | corpus enriquecido, entrada da triagem por abstract |
| `BIB_FILE_DOWNLOAD_PDF` | `OUTPUTS/relevant_abstract_papers.bib` | BibTeX que orienta o download |
| `FOLDER_SAVE_PDF` | `PDFs` | PDFs baixados |
| `PATH_JCR` / `PATH_SCIMAGO` | `ImpactFiles/*.csv` | tabelas de fator de impacto |
| `FILTER_LLM_CONFIG_PATH` | `config/filter_accept_results_llm.yaml` | cláusula do abstract |
| `FILTER_LLM_CONFIG_FULLTEXT_PATH` | `config/filter_accept_results_llm_fulltext.yaml` | cláusula final |
| `FINAL_PAPERS_BIBs_OUTPUT` | `OUTPUTS/final_papers.bib` | BibTeX final |
| `FINAL_RESULTS_FOLDER` | `OUTPUTS/final_results` | pasta de entrega (`--export_final`) |
| `SELECTION_DECISIONS_EXCEL_OUTPUT` | `OUTPUTS/processed_responses/selection_decisions.xlsx` | planilha de decisão |

### Leitura de PDF (Docling)

> `TABLES_OUTPUT_FOLDER` e `IMAGES_OUTPUT_FOLDER` têm o mesmo risco de caminho do markdown: o código usa `OUTPUTS/tables` e `OUTPUTS/images` por padrão (`PDFReader.py:1057-1058`), enquanto o `.conf` usa `PDFs/tables` e `PDFs/images`. Defina os dois explicitamente.

`PDF_PRE_SELECTION_FOLDER` / `PDF_POST_SELECTION_FOLDER`, `PDF_PROCESSING_MODE`
(`pre`|`post`|`both`), `PDF_MAX_CONCURRENT`, `PDF_TIMEOUT_SECONDS`,
`GENERATE_MARKDOWN_OUTPUT`, `MARKDOWN_OUTPUT_FOLDER`, `GENERATE_TABLES_OUTPUT`,
`TABLES_OUTPUT_FOLDER`, `GENERATE_IMAGES_OUTPUT`, `IMAGES_OUTPUT_FOLDER`.

> **`MARKDOWN_OUTPUT_FOLDER` precisa ser `PDFs/markdowns`** (e casar com
> `FOLDER_SAVE_PDF`). Os defaults do código divergem entre módulos
> (`PDFTextExtract.py:27` = `PDFs/markdowns`; `PDFReader.py:1056` = `OUTPUTS/markdowns`;
> `PipelineReport.py:59` = `PDFs/markdowns`): se o docling gravar em `OUTPUTS/markdowns` e
> o full-text procurar em `PDFs/markdowns`, o markdown não é encontrado e o pipeline cai
> silenciosamente no PyMuPDF. O consumidor do markdown na triagem full-text é
> `src/GenerativeAI/PDFTextExtract.py`. O `.conf` atual já traz
> `MARKDOWN_OUTPUT_FOLDER="PDFs/markdowns"` (`.conf:18`) — o problema é evitável por herança.
>
> O `--read_pdfs` exige **docling** instalado (import lazy em `aneta.py:322-323`); o
> `enable_playwright_download` exige Chrome/CDP.

### Variáveis deprecated (não usar numa revisão nova)

`RUN_DEPRECATED_JOBS`, `PATH_ACM`, `PATH_SPRINGER` habilitam o scraping legacy de
ACM/Springer via `--deprecated_abstract` (`aneta.py:132-137`, `src/Config.py:27-28`).
Não fazem parte de uma revisão nova — não defina a variável: o código checa presença (`os.getenv(..., 0)`) e a string `"0"` é truthy. Para desligar, remova a linha ou deixe o valor vazio. O `.conf` atual tem `RUN_DEPRECATED_JOBS=1` (linha 37).

### Variáveis sem default no `.conf` (fallback no código)

`TYPE_DEDUPLICATION` (default `default`; `fuzzy` é lento),
`DOWNLOAD_BROWSER_CONCURRENT` (8, `DonwloadPapers.py:1413`), `DOWNLOAD_CDP_CONCURRENT`
(1, `:2014`), `MAX_SEARCH_RESULTS`, `PAGE_SIZE`, `SCOPUS_VIEW`,
`SPRINGER_EXCLUDE_BIBLIOGRAPHY`, `ANETA_SEARCH_EDITION`, `ANETA_CACHE_DIR`, `PI_BIN`,
`PI_FAST_CONFIG_PATH`. (`FULLTEXT_MAX_CHARS` já está no `.conf:63`, com o mesmo default do código.)

> **`DOWNLOAD_MAX_CONCURRENT` tem default que depende do caminho:**
> `--download_pdf_async` usa **8** (`aneta.py:115`, com piso `max(2, workers)` em `:118`);
> os caminhos sequenciais (`--download_pdf`, `--download_pdf_fast`) usam **1**, porque
> `run_download` cai em `os.getenv("DOWNLOAD_MAX_CONCURRENT", "1")` quando `max_workers`
> não é informado (`DonwloadPapers.py:2231-2236`). **Sete explicitamente** no `.conf` da
> revisão nova, para que o comportamento não dependa da flag escolhida.

> **`PATH_DATA` tem default divergente entre módulos:** `src/Config.py:21` e
> `src/Search.py:18` usam `"Data"`; `FilterRelevantPapers.py:1601` e
> `ExportFinalResults.py:32` usam `".data"`. No macOS `Data` e `.data` são diretórios
> distintos — setar `PATH_DATA` explicitamente é obrigatório, não cosmético.

### Variáveis lidas pelo código e ausentes do `.conf` atual

| Variável | Onde | Papel |
|---|---|---|
| `OPENALEX_API_KEY` | `BibliometryAsync.py:178`, `Proceedings.py:33` | metadados OpenAlex na bibliometria |
| `CROSSREF_EMAIL` | `BibliometryAsync.py:93` | fallback do `mailto` do Crossref |
| `PATH_INCLUDE_FILE`, `PATH_EXLUDE_FILE`, `PATH_EXLUDE_MANUAL_FILE` | `.conf:40-42`; `src/Config.py:42/46/50` | listas de palavras do `--selection` (vazias hoje) |
| `LLM_REQUESTS_PER_SECOND` | `multi_llm_config.py:107-113` | fallback global de rate limit |
| `LLM_RATE_LIMIT_<GROUP>` | `multi_llm_config.py:58-62` | rate limit por grupo |
| `LLM_API_KEY_SIMPLE` / `LLM_MODEL_SIMPLE` | `multi_llm_config.py:167-197` | modo single-LLM legado |

> `DOI_FILE` está no `.conf:6` mas **nenhum código o lê** — é chave morta. O `--selection`
> grava `DOIs.txt` com nome fixo (`Selection.py:885`).

### Chaves do `.conf` atual que as tabelas acima não citam

`FINAL_PAPERS_OUTPUT`, `FINAL_EXCLUDED_PAPERS_OUTPUT`, `FILTER_LLM_RESPONSES_FULLTEXT_PATH`,
`SELECTION_DECISIONS_FULLTEXT_EXCEL_OUTPUT` — estão no `.conf` atual (linhas 56-61) e coincidem com o default do código
(`FilterRelevantPapers.py:1601-1612`, `:1622-1627`). Mantenha os defaults: o relatório do
pipeline e o `--export_final` resolvem esses mesmos nomes (`PipelineReport.py:285`,
`ExportFinalResults.py:241-243`).

> **Não renomeie `BIB_FILE`.** O `--selection` grava sempre com o nome fixo
> `select_bibs.bib` (`Selection.py:852`); `BIB_FILE` só é lido pela etapa LLM e pelo filtro.
> Renomear desacopla as etapas em silêncio: o filtro casa com um bib vazio → 0 relevantes.
> Se precisar de um nome diferente, mude o código, não o `.conf`.

> **`PATH_JCR` e `PATH_SCIMAGO` são obrigatórios na prática.** O `standardize_bib` chama os
> dois leitores **sem guarda** (`Selection.py:110-111`) → `pd.read_csv("")` estoura e o
> `--selection` morre. Os CSVs precisam do cabeçalho canônico JCR
> (`Rank,Full Journal Title,Abbreviated Title,ISSN,Total Cites,Journal Impact Factor`;
> colunas 1, 2, 3 e 5 são lidas, `Selection.py:47-68`). O `scimago.csv` deve estar
> normalizado no **mesmo** cabeçalho — use `ImpactFiles/ajust_scimago.py`.

---

## 10. `ImpactFiles/` — tabelas de fator de impacto

Versionadas em `ImpactFiles/jcr.csv` e `ImpactFiles/scimago.csv` (com os `.xlsx` brutos
como origem). São dado, não configuração: **não precisam mudar por revisão**, mas precisam
existir e estar no formato certo, ou o `--selection` e o enriquecimento JCR quebram.

---

## 11. `protocol.md` — o registro citable

Documento legível da metodologia. Deve coincidir com o YAML do protocolo e com as cláusulas
de filtro. Mínimo:

1. Título, data, framework (PRISMA-P)
2. Objetivo e contexto
3. PRQ / ARQ / SQ
4. Critérios de elegibilidade (AC / RC)
5. Fontes de informação: bases, chaves, exclusões (ex.: arXiv), janela temporal
6. Estratégia de busca: `search_string` e `filter_string` + o resultado da auditoria de escopo
7. Procedimento de seleção: painel multi-LLM, limiares, regra de mínimo de votos
8. Regras de exclusão e limitações
9. Data e.versionamento do protocolo

---

## 12. Checklist de validação

```bash
PY="$(bash .agents/skills/aneta-runner/scripts/ensure_env.sh "$PWD")"

# 1. Protocolo
"$PY" .agents/skills/slr-protocol/scripts/validate_protocol.py config/research_questions.yaml

# 2. Busca (parse da DSL + SQL; com --bib faz a auditoria de escopo)
"$PY" .agents/skills/slr-search-strategy/scripts/validate_search.py config/search_config.yaml
"$PY" .agents/skills/slr-search-strategy/scripts/validate_search.py config/search_config.yaml \
  --bib CAMINHO/BIBTEX_ENRIQUECIDO --audit verificacao-filtro.csv

# 3. Painéis de LLM (imprime N resolvidos por grupo)
"$PY" .agents/skills/slr-llm-config/scripts/validate_llm_groups.py ABSTRACT FULL_TEXT

# 4. Cláusulas de inclusão, dimensionadas pelo painel
"$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
  config/filter_accept_results_llm.yaml --panel-size N_ABSTRACT
"$PY" .agents/skills/slr-inclusion-criteria/scripts/validate_filter.py \
  config/filter_accept_results_llm_fulltext.yaml --panel-size N_FULL_TEXT

# 5. Detecção de fase / funil (escreve pipeline_report.md, pipeline_funnel.csv,
#    pipeline_metrics.json em .data/OUTPUTS; `pipeline_log.jsonl` é anexado pelas etapas, não por este comando)
PYTHONUNBUFFERED=1 "$PY" aneta.py --pipeline_report >/dev/null 2>&1 || true
```

Checklist de conteúdo:

- [ ] `principal_research_question` é uma pergunta única e respondível
- [ ] Todo `ac*`/`rc*` é operacional e decidível (o LLM consegue votar yes/no)
- [ ] Chaves no padrão `arq*`/`sq*`/`ac*`/`rc*`
- [ ] Pelo menos uma base habilitada; todas com chave em `config/.env`
- [ ] `search_string` parseia (parênteses e aspas balanceadas, operadores válidos)
- [ ] Wildcard só onde suportado
- [ ] `filter_string` rodou sobre o corpus **enriquecido** e a auditoria CSV foi revisada
- [ ] Nenhum positivo conhecido removido pelo filtro de escopo
- [ ] Cláusula de abstract e de full-text dimensionadas para o painel atual
- [ ] `validate_llm_groups.py` reporta **todos** os clientes resolvidos, sem `DROPPED`
- [ ] Pastas de votos de LLMs fora do painel arquivadas (ou a escolha foi registrada)
- [ ] `LLM_OVERWRITE_*=false` (retomada habilitada)
- [ ] `config/.env` não está no índice do git
- [ ] `protocol.md` escrito e consistente com o YAML
- [ ] `PATH_DATA` isolado para esta revisão (valor **novo**, não `.data`)
- [ ] Todas as chaves de `general_config.yaml` escritas explicitamente (ausente = OFF, exceto bibliometria assíncrona)
- [ ] `DOWNLOAD_MAX_CONCURRENT` definido explicitamente
- [ ] `MARKDOWN_OUTPUT_FOLDER` = `PDFs/markdowns` (casa com `FOLDER_SAVE_PDF`)
- [ ] docling instalado (para `--read_pdfs`) e Chrome disponível (para Playwright)
- [ ] `pi` instalado se houver clients pi (`npm install -g @earendil-works/pi-coding-agent`; o `ensure_env.sh` faz isso) e autenticado em cada provider

---

## 13. Armadilhas (ordenadas por gravidade)

1. **CWD precisa ser a raiz do repo.** Vários módulos resolvem config por
   `os.path.abspath("config/…")` relativo ao CWD (`Search.py:22`, `Selection.py:513`,
   `EnrichBibtexAsync.py:761`, `EnrichBibtex.py:984`, `DonwloadPapers.py:575`,
   `Bibliometry.py:59`, `BibliometryAsync.py:336,406`, `FilterRelevantPapers.py:125`,
   `LLMUtilExcel.py:12,293`). Rodar de outro diretório → `FileNotFoundError`.
2. **`Config` (C maiúsculo) vs `config` — falha silenciosa em Linux.**
   `LLMUtils.py:155-156` e `:234-235` montam `<PROJECT_PATH>/Config/...`. Em macOS isso
   resolve para `config/` (mesmo inode, filesystem case-insensitive); em filesystem
   case-sensitive **não resolve**, o `except` devolve `""` e o prompt vira lista vazia —
   "0 prompts individuais" **sem erro**, e a triagem roda vazia. A mesma(instance) problema
   aparece em `LLMUtilExcel.py:293` (`../../Config/research_questions.yaml`), onde o
   efeito é degradação da legenda das perguntas. Mitigação: symlink `Config → config`, ou
   corrigir os paths.
   (`_find_research_questions_yaml`, `LLMUtilExcel.py:423-435`, é case-robust — testa
   `"Config"` e `"config"` — e lá não há problema.)
3. **Enriquecimento e seleção leem os mesmos `.bib` in-place.** `PATH_DATA/.bibs/<base>/*.bib`
   é mutado por `--enrich*` e relido por `--selection`. Dados enriquecidos da revisão
   anterior vazam para a nova se o `PATH_DATA` for reaproveitado. **Use um `PATH_DATA`
   novo.**
4. **O painel de LLM não está no YAML.** Vive em `config/.env`
   (`LLM_CLIENTS_<GRUPO>`). Se o revisor só editar `config/*.yaml`, a triagem não tem painel
   — ou fica com o single-LLM legado, que tem **prioridade** sobre o YAML `pi`.
5. **`PATH_EXLUDE_MANUAL_FILE` exclui por título, após a dedup**
   (`Selection.py:572-577`). Um arquivo herdado da revisão anterior exclui silenciosamente
   títulos da nova. Confirme que as listas estão vazias.
6. **`config/Deprecated/DeprecatedConfigPythonFile/Config.py` é fonte de verdade fora do
   YAML.** Importado por `src/Config.py:5-8`; `condition_include` retorna `True`
   incondicionalmente (`Config.py:69`), `condition_exclude` retorna `False` (`:91`). Editar
   ali muda a seleção sem nenhum sinal nos arquivos de metodologia.
7. **`PATH_JCR`/`PATH_SCIMAGO` quebram o `--selection` se ausentes** (`Selection.py:110-111`,
   sem guarda) e exigem o cabeçalho canônico JCR.
8. **As 7 chaves obrigatórias do `.conf` para o filtro de abstract** — sem default, `KeyError`
   (`FilterRelevantPapers.py:132-145`).
9. **Trocar o painel sem tratar as pastas de votos antigos.** A consolidação conta **toda**
   subpasta de `raw_responses*/`; votos de um LLM que saiu do painel continuam contando.
10. **Vote guard incompatível com o painel.** Com 3 votadores, `total_responses >= 4` nunca
    é verdadeiro e nada é selecionado. `validate_filter.py --panel-size` pega isso.
11. **`filter_string` usa colunas implícitas.** `type_publication` sempre existe (vem de `ENTRYTYPE`)
    `year` ausente vira 0; só alguns textos são minúsculos durante a query.
12. **O cache de busca é compartilhado entre revisões**
    (`~/.cache/aneta/search/<base>/<sha>.zip`, chave = base + query + `MAX_SEARCH_RESULTS` +
    `PAGE_SIZE` + `ANETA_SEARCH_EDITION` + constante de esquema (`SCOPUS_VIEW` só entra para Scopus); só Springer soma `SPRINGER_EXCLUDE_BIBLIOGRAPHY`. A raiz pode ser trocada por `ANETA_CACHE_DIR`). Mesma query → **reaproveita os
    resultados da revisão anterior**. Desejável para reprodutibilidade, surpreendente se não
    for intencional; bumpe `ANETA_SEARCH_EDITION` para forçar nova coleta.
13. **O README documenta um formato de `LLM_CLIENTS_*` desatualizado** (JSON em vez de CSV
    de ids) — ver §6.2.
14. **`config/aditional_prompts.yaml` não tem consumidor** — nenhum hit em `src/`,
    `aneta.py` ou `tests/`. O `docs/tecnica/configuracao.md` o listava como "prompts
    auxiliares"; a lista foi corrigida. Pelo mesmo critério, os `*.original.yaml` e os
    `json_schema_*.json` de `src/GenerativeAI/` não têm call site (`read_json_schema`,
    `LLMUtilExcel.py:22-36`, nunca chamada).
15. **`docs/tecnica/configuracao.md` omite `config/Deprecated/*` e `ImpactFiles/`** do
    inventário de configuração, que são dependências reais do runtime — a seção foi
    completada.
16. **O cache `final_json` ignora `PATH_DATA`.** A escrita vai para
    `<repo>/.data/OUTPUTS/processed_responses/final_json` (`LLMUtilExcel.py:209` + `:385`,
    chamada **sem** `base_dir`) enquanto a leitura procura
    `<PATH_DATA>/OUTPUTS/processed_responses/final_json` (`:287-290`). Com
    `PATH_DATA ≠ .data`, o cache nunca é reaproveitado (reprocessamento a cada
    `--process_responses`) e fica uma pasta `.data` fantasma no repo. O mesmo ocorre no full-text: `run_process_responses_fulltext` (`aneta.py:429-431`) passa `raw_responses_fulltext` e grava o cache no `.data` do repo.
17. **Dependências de runtime não são config.** `--read_pdfs` exige **docling**
    (import lazy em `aneta.py:322-323`); `enable_playwright_download` exige Chrome/CDP.

---

## 14. Ordem de execução do pipeline

Todos os caminhos resolvidos sob `PATH_DATA`. Rodar **da raiz do repo**.

```bash
# Fase 1 — Busca
"$PY" aneta.py --search
"$PY" aneta.py --enrich_async          # recomendado antes do --selection; refaça após cada --search
"$PY" aneta.py --selection             # aplica filter_string + dedup

# Fase 2 — Triagem por abstract
"$PY" aneta.py --abstract_classifier_llm_one_on_one_async
"$PY" aneta.py --process_responses     # consolida votos por `_response_id`
"$PY" aneta.py --filter_relevant_papers # aplica a cláusula SQL -> relevant_papers.json

# Fase 2.5 — Bibliometria (opcional)
"$PY" aneta.py --bibliometry_async --stage post_abstract

# Fase 3 — Aquisição
"$PY" aneta.py --download_pdf_async     # alternativa só para os faltantes; precisa de terminal (sem TTY não faz nada): --download_pdf_assisted
"$PY" aneta.py --read_pdfs              # docling -> markdown (opcional; sem markdown, o full-text extrai o PDF com PyMuPDF)

# Fase 4 — Triagem por texto completo
"$PY" aneta.py --fulltext_classifier_llm_async
"$PY" aneta.py --process_responses_fulltext
"$PY" aneta.py --filter_final_papers

# Fase 5 — Bibliometria final
"$PY" aneta.py --bibliometry_async --stage final

# Fase 6 — Entrega
"$PY" aneta.py --pipeline_report
"$PY" aneta.py --export_final
```

Atalhos: `--select_abstracts` = `--process_responses` + `--filter_relevant_papers`;
`--select_fulltext` = `--process_responses_fulltext` + `--filter_final_papers`.

Flags do `aneta.py` que este guia não cita (versões síncronas e auxiliares): `--enrich`, `--bibliometry`, `--abstract_classifier_llm`, `--abstract_classifier_llm_one_on_one`, `--fulltext_classifier_llm`, `--bibtex_to_json`, `--download_pdf`, `--download_pdf_fast`. Modificadores: `--llm MODELO_OU_ID` (classifica só com um LLM), `--bib CAMINHO` (bibliometria) e `--stage both`. Lista completa em `aneta.py:494-531`.

Fluxo de artefatos:

```
.data/.bibs/<base>/*.bib
  -> OUTPUTS/select_bibs.bib
  -> OUTPUTS/raw_responses/<cliente>/response_*_raw.txt
  -> OUTPUTS/processed_responses/combined_responses_consolidated.json
  -> OUTPUTS/relevant_abstract_papers.bib
  -> PDFs/*.pdf  (+ PDFs/markdowns/*.md)
  -> OUTPUTS/raw_responses_fulltext/<cliente>/response_*_raw.txt
  -> OUTPUTS/processed_responses/combined_responses_fulltext_consolidated.json
  -> OUTPUTS/final_papers.bib
  -> OUTPUTS/final_results/
```

---

## 15. Isolamento e snapshot

Antes de iniciar uma revisão nova sobre o mesmo checkout:

1. **Snapshot** do material da revisão anterior para `.slr-archive/<YYYY-MM>_<slug>/`:
   `protocol.md`, `config/*.yaml`, a referência do bloco LLM, e
   `.data/OUTPUTS/final_results`. **Nunca copiar `config/.env`** (segredos).
2. **Não apagar `.data` sem confirmação explícita** — exclusões são reais.
3. **Apontar `PATH_DATA` para uma pasta nova** (ex.: `.data/slr-2026-01`, ou `.data-v2`).
   **Não** reaproveite `.data`: o valor atual do `.conf` já é `.data` (`.conf:4`), então
   apontar para `.data` não isola nada. O que precisa ficar fora da revisão nova:
   - o corpus enriquecido — `--enrich*` muta `.bib` **in-place**
     (`EnrichBibtexAsync.py:789,839,1060`), e `--selection` relê os mesmos arquivos;
   - os PDFs e o markdown (`FOLDER_SAVE_PDF`, `MARKDOWN_OUTPUT_FOLDER`);
   - os votos de `raw_responses*/` (que contam na consolidação, §5.3);
   - o cache `final_json` — que, pela armadilha 16, ignora `PATH_DATA` e precisa ser
     removido do `<repo>/.data` à mão.
4. Se o painel de LLM mudar, **arquivar as pastas de votos antigos** para fora de
   `raw_responses*/`, ou decidir conscientemente mantê-las.
5. Se a estratégia de busca mudar o suficiente para alterar a query, considerar bumpear
   `ANETA_SEARCH_EDITION` para invalidar o cache de busca compartilhado.

---

## 16. Referência rápida — o que muda a cada revisão

| Arquivo | Muda? | Autor |
|---|---|---|
| `config/research_questions.yaml` | **sempre** | humano (via `slr-protocol`) |
| `config/search_config.yaml` | **sempre** | humano (via `slr-search-strategy`) |
| `config/filter_accept_results_llm.yaml` | **sempre** | humano (via `slr-inclusion-criteria`) |
| `config/filter_accept_results_llm_fulltext.yaml` | **sempre** | humano (via `slr-inclusion-criteria`) |
| `config/.env` | **sempre** (roster; chaves se mudarem de provider) | humano (via `slr-llm-config`) |
| `protocol.md` | **sempre** | humano (via `slr-protocol`) |
| `config/general_config.yaml` | em parte (enrichment, download, bibliometria) | humano (via `slr-project-config`) |
| `.conf` | em parte (`PATH_DATA`, limiares, `FULLTEXT_MAX_CHARS`) | humano (via `slr-project-config`) |
| `config/pi_fast.yaml` | só se usar clients `pi` | humano (via `slr-llm-config`) |
| `config/fulltext_base_prompts.yaml` | raro (só se mudar o contrato de resposta) | humano |
| `src/GenerativeAI/abstract_base_prompts_one_on_one.yaml` | raro (idem) | humano |
| `ImpactFiles/*.csv` | não (dado, não config) | — |
| `config/Deprecated/**` | **não** (manter no-op) | — |

---

## 17. Lacunas operacionais

Itens que mudam o resultado da revisão e que as seções anteriores não cobriam (achados da validação por código):

- **Re-rodar `--search` substitui o corpus enriquecido.** O cache troca `.bibs/<fonte>` inteiro a cada busca (`src/SearchCache.py:57-74`, `src/Search.py:35-37`). Depois de qualquer `--search`, rode `--enrich_async` de novo.
- **Full-text sem `.md` e sem `.pdf`** vai para `pending` e não é excluído (`src/GenerativeAI/LLMSelectPapersByFullTextAsync.py:167-170`). Resolva esses casos antes de fechar a triagem.
- **`--download_pdf_assisted` precisa de terminal:** usa `input()` (`src/DonwloadPapers.py:1887`) e prompts de Cloudflare (`:1793`). Sem TTY, o `EOFError` é tratado e a etapa retorna sem baixar nada.
- **Pastas de PDF:** `--read_pdfs` lê `PDFs_PreSelection` e `PDFs` (`src/PDFReader.py:707`, `:838-839`), conforme `PDF_PROCESSING_MODE` (`.conf:34`).
- **Dependências:** docling é obrigatório em `pyproject.toml` e está comentado em `requirements.txt`. O PyMuPDF é o fallback real do full-text (`pyproject.toml:57`, `requirements.txt:43`).
- **Setup:** `config/.env` não vai para o git. Copie-o do checkout de origem para o novo; não copie `.slr-archive/` com ele. O `protocol.md` é criado por revisão.
- **Windows:** `ensure_env.sh` usa `Scripts/python.exe`, ignora o stub `python3` da Microsoft Store, exige Python ≥ 3.12.7 e prefere 3.12. Com 3.14, o `numpy<2` tenta compilar e falha (observado). `ANETA_PYTHON` vale só na criação do venv (um venv existente é mantido) e não aceita caminho com espaços. O script instala o `pi` quando `config/pi_fast.yaml` declara clients (um client com `enabled: false` ainda conta como uso).
- **Prompt legado:** `src/GenerativeAI/abstract_base_prompts.yaml` ainda é usado por `run_prepare_base_prompt` (`src/GenerativeAI/LLMUtils.py:157`; `src/GenerativeAI/LLMSelectPapersByAbstract.py:649`), além do template one-on-one que este guia cita.
- **`PROJECT_PATH`** é definido em `aneta.py:44-46`. Sem ele, `LLMUtils.py:153` e `:232` caem em `src/GenerativeAI`.
- **`validate_filter.py` sem `--panel-size`** pula a checagem de guardas impossíveis (`.agents/skills/slr-inclusion-criteria/scripts/validate_filter.py:64-65`). Passe sempre o tamanho do painel.
