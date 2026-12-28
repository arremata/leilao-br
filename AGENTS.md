# Arremate — Project Vision & Architecture

## Plain-language product delivery

### Required visual contract

All new or changed platform interface must follow
`docs/PLATFORM_DESIGN_SYSTEM.md`, inheriting the home LP contract at
`C:/Projetos/GL2/landing-page/DESIGN-SYSTEM.md`. Use pill action buttons with
`--ui-radius-pill` and `sm`/`md`/`lg` height variants (2.5/3/3.25rem), shared typography and color tokens,
`.0625rem` action/surface borders, and consistent interaction states. All new
layout dimensions use REM and named tokens in `frontend/src/design-system.css`;
do not fix the browser root font size or introduce numeric inline React lengths.
Run `npm run lint:design` alongside frontend lint/build.
The user's later platform choice overrides the LP filled hover: use a thin
brand border on hover, preserving the normal background/text. Persistent
selection must have its own accessible state and must not be imitated by hover.
Filled brand actions and selected controls use a thin inset white hover ring
inside the purple fill, preserving the purple outer border;
unselected white controls use a thin brand hover border. Navigation links are pill.
Do not copy legacy `.btn`, `.tag` or inline styling as a new standard. Existing deviations
are migration work, not approved alternatives. Review each changed component
at desktop/mobile sizes, including alignment of conditional content.

The people requesting changes may describe only what they want to experience in
the product. Do not require them to provide technical specifications, file names,
test commands, or implementation details. Translate their product language into
measurable acceptance criteria, inspect the relevant code and data contracts, and
make reasonable product-consistent decisions. Ask a question only when different
answers would materially change product behavior or risk.

### Required delivery workflow

1. Work in an isolated feature branch or worktree; never commit directly to
   `main`.
2. Restate the desired outcome and infer concise acceptance criteria.
3. Implement the complete change, including relevant tests and this changelog.
   Keep `docs/PRODUCT_CONTEXT.md` aligned when current user-facing capabilities
   or constraints change. Record accepted durable product choices in
   `docs/PRODUCT_DECISIONS.md`, but keep implementation details out of it.
4. Run proportionate verification. Backend changes require relevant pytest
   coverage; frontend changes require lint, a production build, and browser
   validation at relevant desktop/mobile sizes. Check the browser console.
5. Commit and push the feature branch. Wait for the Vercel branch preview and
   retrieve its URL with `scripts/preview-url.sh` when useful.
6. Verify the preview before presenting it. Give the requester a plain-language
   summary, the preview link, and a short click-by-click validation checklist.
7. Do not open the production PR until the requester confirms the preview is
   correct. After confirmation, open a PR to `main`, complete every section of
   the PR template, and leave it unmerged for the production owner.
8. Never press Merge, enable auto-merge, bypass a rule, dismiss a failed check,
   or deploy around the PR. All required checks must pass, then
   `GustavoAdamee` manually merges the PR; that explicit merge action is the
   production approval.
9. After deployment, smoke-test production and report the result. If it fails,
   stop and recommend reverting the PR to the last healthy deployment.

### Preview production-data contract

- Vercel previews must run the branch's code against the real production catalog
  so product validation uses representative data.
- Preview may use `PREVIEW_DATABASE_URL` or a `DATABASE_URL` scoped to Preview;
  this project intentionally points it at the production transaction pooler.
- Preview writes are disabled by default in code and enabled only when
  `ARREMATE_PREVIEW_ALLOW_WRITES=true`. When enabled, treat every persistent
  preview action exactly like a production action and test new write paths.
- Never run ingestion, migrations, destructive commands, or broad data repair
  from a preview without an explicit user request. Never expose database
  credentials to the browser or PR logs.
- Preview URLs are intentionally public so nontechnical validators can open them
  without a Vercel account. Treat every preview endpoint as internet-accessible;
  do not add a new production write path without explicit review and bounded,
  non-destructive behavior. The preview UI must visibly state that it uses
  production data and that actions may alter production.

### Review ownership

`GustavoAdamee` is the production release owner. Because GitHub does not count a
PR author's review of their own PR, the protected workflow uses Gustavo's manual
merge after every required check for PRs authored by Gustavo. A PR authored by
anyone else requires a fresh approving review from Gustavo for its current head
commit; a later push invalidates that approval. The required `Owner approval`
status enforces both cases. Changes to database models or migrations, ingestion,
enrichment or financial rules, authentication, secrets, permissions, GitHub
Actions, or Vercel configuration must be called out as sensitive in the PR even
when the requested behavior is otherwise simple.

The human playbook is in `docs/SHIP_WITH_AGENT.md`.

## Product Vision

**Arremate** is a demo of a future Brazilian real estate auction intelligence platform. The goal is to map all real estate auctions in Brazil and provide AI-powered analysis that makes auction investing accessible and safer. Properties are sold at 30-70% below market value but carry complex legal risks — Arremate automates the research that today takes a full day and R$ 200-800 in legal fees into a 3-minute analysis.

## Current Status: Demo Ready

The platform is demo-ready with 3 real Brazilian auction properties, real property photos, real market data (comparables, price/m² trends), and a responsive PWA frontend. Backend serves seed data via FastAPI; frontend consumes it. Deployed to Vercel (frontend + serverless backend).

```
leilao/
├── backend/                 # Python — API + AI pipeline
│   ├── api.py               # FastAPI server (port 8000)
│   ├── app.py               # Gradio UI (legacy)
│   ├── analyze.py           # CLI entry point
│   ├── config.py            # Settings (LiteLLM proxy key)
│   ├── graph/               # LangGraph agent pipeline
│   │   └── contracts.py     # Pydantic data contract (AuctionPropertyResult)
│   ├── tools/               # Web scraper, PDF parser, search, property scraper
│   ├── tests/               # pytest suite
│   ├── data/                # seed.json + results.json persistence
│   ├── requirements.txt
│   └── .env
├── frontend/                # React 19 SPA (Vite, port 5173)
│   └── public/photos/       # Real auction property photos
├── vercel-backend/          # Vercel serverless backend (synced seed.json)
├── docs/                    # Design docs and plans
├── .venv/                   # Python virtual environment
└── Makefile, dev.sh         # Dev scripts
```

```
┌─────────────────────────────────────────────┐
│           Frontend (React SPA)               │
│  Feed · Watchlist · History · PropertyDetail │
│  Backend-driven data (seed + live analysis)   │
└──────────────────────┬──────────────────────┘
                       │  /api/* (Vite proxy → :8000)
┌──────────────────────┴──────────────────────┐
│           API Server (FastAPI)                │
│  GET /properties  ·  POST /analyze           │
│  JSON file persistence (data/results.json)    │
│  Seed data loaded on startup (data/seed.json) │
└──────────────────────┬──────────────────────┘
                       │
┌──────────────────────┴──────────────────────┐
│         AI Agent Pipeline (LangGraph)         │
│  Discovery → Planner → [Market, Legal]        │
│  → Scoring → Output                          │
└──────────────────────────────────────────────┘
```

## AI Agent Pipeline

The core intelligence — currently a standalone script, will become the backend service.

### Agents

| Agent | Model (via litellm proxy) | Purpose |
|-------|---------------------------|---------|
| Discovery | `openai/claude-sonnet-4.6` | Scrape auction URL, extract metadata + PDF links, download + parse PDFs |
| Planner | `openai/claude-opus-4.6` | Extract property metadata from PDFs, create research plan |
| Market Analyst | `openai/gpt-5.4` | Research market prices, comparables, appreciation, liquidity, tendencies |
| Legal Analyst | `openai/claude-sonnet-4.6` | Assess legal risks: liens, debts, judicial disputes, zoning, permits, occupation |
| Scoring | (rule-based, no LLM) | Compute 0-100 score, risk flags (J/F/L/O), projected ROI |
| Output | (rule-based, no LLM) | Build `AuctionPropertyResult` JSON for frontend consumption |

### Workflow

```
URL → Discovery → Planner → [Market (parallel), Legal (parallel)] → Scoring → Output → JSON
```

### Tools

- **Web Scraper** (Playwright with stealth) — scrapes auction listing pages
- **PDF Downloader** — downloads PDFs from extracted URLs
- **PDF Parser** (PyMuPDF + pytesseract OCR fallback) — extracts text from edital PDFs
- **Property Scraper** (Bright Data Web Unlocker + local Playwright parser) —
  collects comparables from QuintoAndar, ImovelWeb and Chaves na Mão

## Data Contract

The `AuctionPropertyResult` Pydantic model (`backend/graph/contracts.py`) is the single source of truth for the frontend shape. It serializes to camelCase JSON matching what the React components expect.

Key fields: `id`, `score` (0-100), `minBid`, `market`, `discount`, `roi`, `risk` (J/F/L/O flags), `occupancy`, `endsAt`, `auctionType` (Judicial/Extrajudicial), `praca` (1ª praça/2ª praça or null), `modalidade` (Licitação aberta/Venda direta), `auctioneer`, `court`, `photoUrl`, `auctionUrl`, plus optional detail objects: `viability` (risk dimensions, alerts, description, features), `marketDetail` (indicators, trend, comparables), `costs` (line items), `edital` (process, creditor, liens, payment terms).

Frontend starts with an empty property list and populates exclusively from `GET /properties`. Seed data (`backend/data/seed.json`) loads into `results.json` on API startup via `_merge_seed()`, providing 3 real auction properties (a1, a2, a3).

**Important:** `market` field should reflect real comparable sales data, not just the official auction appraisal. `discount` and `roi` derive from the gap between `minBid` and `market`. When updating seed data, always sync to `vercel-backend/seed.json` and clear `backend/data/results.json`.

## Competitors

- **ProLeilão** (proleilao.com.br): Auction aggregation, basic property data, no AI analysis
- **SpyLeilões** (app.spyleiloes.com.br): Auction aggregation with map view, pricing data, no AI analysis
- **Smart Leilões**: Auction aggregation, no AI analysis

## Future Product (from general_context.md)

The full platform will include:
- **Feed**: 3-column grid with real photos, score badges, countdown, filters (praca, type, occupancy, score, city)
- **Analysis Modal**: 4 tabs (Viabilidade, Mercado, Encargos, Juridico)
- **Fiscal Tables**: cobertura nacional de ITBI com referências municipais progressivas e emolumentos por estado (IRIB)
- **Investor Profile**: Onboarding quiz, personalized feed
- **Monetization**: Free (3/mo), Essencial R$97, Pro R$197, Expert R$490, Escritorio R$790/mo
- **Legal Analysis**: Premium R$197 per property, lawyer review with ONR/DataJud

## Roadmap

### Phase 1 - Demo (Current)
- AI agent pipeline with LangGraph
- FastAPI backend with JSON file persistence
- React SPA with backend-driven data (seed + live analysis)
- URL input → full analysis → property card in feed

### Phase 2 - Live Aggregation
- Scheduled scraper for major auctioneers (Mega Leiloes, Zuk, Sold, CEF, BB, etc.)
- Property images from listings
- Database (PostgreSQL) replacing JSON file
- User authentication

### Phase 3 - Full Platform
- Map view with Airbnb-style filters
- Investor profile and onboarding
- Expand reviewed municipal ITBI references and state registry-fee tables
- Watchlist, alerts, batch analysis
- Subscription tiers and credit system

## Tech Stack

| Component | Current | Future |
|-----------|---------|--------|
| Language | Python 3.12+ | Python 3.12+ |
| Agent Framework | LangGraph | LangGraph |
| LLM Access | LiteLLM + Proxy | LiteLLM + Proxy |
| LLM - Discovery | Claude Sonnet 4.6 | Claude Sonnet |
| LLM - Planner | Claude Opus 4.6 | Claude Opus |
| LLM - Legal | Claude Sonnet 4.6 | Claude Sonnet |
| LLM - Market | GPT-5.4 | GPT-5.4 |
| API | FastAPI | FastAPI |
| Frontend | React 19 + Vite | React + Mapbox |
| PDF Parsing | PyMuPDF | PyMuPDF |
| Market research | Managed listing collection | Managed listing collection |
| Web Scraping | Bright Data + direct HTML parser | Bright Data + direct HTML parser |
| Persistence | JSON file | PostgreSQL |
| Deployment | Local | Docker + AWS/GCP |

## Changelog

- **2026-12-28** — Criou a importação da lista oficial da Caixa baixada por uma
  pessoa, porque a coleta automática falha desde 28/11. A Action "Caixa manual
  list import" lê o arquivo da branch `lista-caixa`, não abre as páginas
  protegidas da Caixa (só confere se a foto existe) e
  recusa listas sem data ou com mais de 7 dias. Quando um imóvel muda de
  modalidade, as datas e os preços do leilão anterior são apagados. A API do
  catálogo passou a informar `lastSeenAt`, a data em que o imóvel foi visto na
  lista.
- **2026-10-20** — Corrigiu a casa da logo para seguir a logo oficial: as
  paredes deixaram de sair por cima do telhado (os dois "calombos"). Vale para
  a casinha do topo, o favicon, os ícones do app (192, 512 e iPhone) e o ícone
  PWA, agora idênticos aos da LP. Atualizou o cache do service worker para
  trocar os ícones antigos nas próximas visitas.
- **2026-10-19** — Unificou o favicon da plataforma com o da LP: círculo roxo
  preenchido até as bordas, com a casa branca centralizada. Atualizou o cache
  do service worker para substituir o favicon anterior nas próximas visitas.
- **2026-10-19** — Preparou a ingestão da Caixa para expansão controlada a SP:
  snapshots vazios, com schema inesperado ou queda abrupta agora são recusados
  antes de qualquer escrita; o lote auxiliar diário passou de 80 para 160
  páginas por UF e usa cursor persistente, permitindo que uma reexecução no
  mesmo dia continue do próximo imóvel. O upsert passou a carregar imóveis
  existentes em lote, fotos ausentes ganharam espera exponencial, a Action
  resume volume, duração e trabalho adiado por UF e uma amostra real de SP
  cobre o contrato do CSV. A geocodificação saiu da importação principal para
  uma Action manual, limitada e com cache por endereço, e os enriquecimentos
  específicos da Caixa passaram a ser expostos pelo adapter da fonte.

- **2026-10-19** — Passou a preencher lacunas de preço de mercado com a mediana
  das referências válidas da mesma cidade quando ainda não há amostra para o
  mesmo tipo de imóvel. O fallback aparece como estimativa de baixa confiança,
  explica que não há imóveis equivalentes e nunca apresenta anúncios de outros
  tipos como comparáveis; cidades sem qualquer referência e terrenos continuam
  sem extrapolação automática. Todo imóvel elegível recebe uma análise mesmo
  sem preço de mercado, permitindo 100% de cobertura analítica sem transformar
  ausência de evidência em valor; a rotina de mercado verifica todas as análises
  ausentes ou desatualizadas a cada ciclo e só regrava as necessárias.

- **2026-10-19** — Separou falha real do catálogo de indisponibilidade nas
  fontes auxiliares. A ingestão diária da Caixa continua vermelha quando o CSV,
  banco ou uma UF falha, mas páginas de detalhes bloqueadas agora geram alerta
  sem impedir a rematerialização das análises. O lote diário de detalhes ficou
  limitado e alterna diariamente o ponto inicial, evitando timeout e repetição
  eterna dos mesmos bloqueios. Nos comparáveis, falhas transitórias
  dos portais permanecem registradas para retry e visíveis no resumo sem
  derrubar uma rodada operacionalmente concluída.

- **2026-10-07** — Tornou backfills completos de referências retomáveis sem
  cobrar novamente regiões já concluídas: uma execução forçada pode selecionar
  apenas jobs não tentados desde o início da campanha. Runs forçadas também
  rematerializam todas as análises desatualizadas, inclusive quando uma coleta
  anterior atingiu o timeout depois de já persistir referências parciais.

- **2026-10-07** — Otimizou a atualização das referências de mercado sem mudar
  as regras de preço: QuintoAndar, ImovelWeb e Chaves na Mão passam a ser
  consultados em paralelo controlado, o HTML renderizado pela Bright Data é
  lido sem iniciar Chromium e o mesmo cliente é reutilizado no lote. Jobs usam
  lease recuperável e transações curtas; materialização e relatório deixaram
  de fazer consultas por imóvel, somente análises afetadas são refeitas e a
  cobertura conta apenas análises atuais. A Action ganhou dependências mínimas,
  deadlines próprios, inputs validados e métricas por fonte.
  Execuções manuais também podem forçar um lote pequeno antes da data normal de
  atualização, sem alterar o agendamento e sem repetir o mesmo job na mesma run.
- **2026-10-07** — Levou a aba "Quanto você vai pagar" ao padrão Client First.
  Campos de valor com uma aparência só (2.5rem; o orçamento, pergunta
  principal, com 3rem), números na fonte do texto, seções separadas por espaço
  e linha em vez de caixas aninhadas, tabela de custos compacta com o total em
  destaque e ações de apoio ("Recomeçar", "Restaurar sugestão", "Voltar ao
  valor inicial") como botões discretos. O CSS da aba foi reescrito só com
  tokens e regras antigas com `!important` saíram. Nenhum texto, cálculo ou
  função mudou.

- **2026-10-06** — Reorganizou o topo da página do imóvel em um bloco
  compacto: foto ao lado do tipo, endereço com bairro/cidade/UF, selos de
  situação, avaliação da Caixa e um quadro por rodada, com a vigente destacada,
  prazo e economia da 2ª sobre a 1ª. Documentos oficiais ficam no mesmo quadro;
  as abas da análise vêm logo abaixo como ação principal, e “Ver leilão na
  Caixa”/“Salvar” ficam discretos no topo. Descrição e características saíram
  do topo. Nenhum preço, link ou regra mudou.

- **2026-10-06** — Adotou o padrão visual Client First da LP como contrato da
  plataforma: tokens em REM e classes em `frontend/src/design-system.css`,
  regras em `docs/PLATFORM_DESIGN_SYSTEM.md` e checagem `npm run lint:design`.
  Botões, selos e abas em pill; hover por borda e seleção persistente; todos os
  botões da página do imóvel com a mesma altura (2.5rem); primeira aba do
  imóvel migrada para REM. Espaçamentos vêm de tokens por função
  (`--ui-gap-*`, `--ui-pad-*`), com o ritmo do celular definido uma vez no
  `:root`; o `lint:design` bloqueia espaçamento escrito à mão.

- **2026-10-06** — Ajustou a rotina programada de referências de mercado à
  latência observada no Bright Data. Cada execução passou de 30 para no máximo
  10 regiões, mantendo margem dentro do limite da Action. Falhas isoladas
  continuam registradas e sujeitas a nova tentativa, mas só deixam a execução
  vermelha quando nenhuma região selecionada produz atualização ou resultado
  vazio válido; materialização e cobertura continuam sendo reportadas sempre.

- **2026-10-06** — As principais palavras do leilão ganharam explicação nos
  cards e na página do imóvel: tipo de venda, rodadas, valor inicial, valor de
  avaliação, imóveis parecidos, total até a chave, ocupação, FGTS e
  financiamento. Nada marca a palavra em repouso; ao passar o mouse ela muda de
  cor e abre um cartão com o termo, a frase do dicionário e o link para o
  verbete no `www`. No celular, o toque explica e não abre o imóvel. As linhas
  de custo ficaram de fora porque já têm o "?" próprio. O texto vem do
  dicionário da landing (fonte única), copiado por
  `frontend/scripts/sync-glossary.mjs` para
  `frontend/src/content/glossary.generated.js`. O perfil ganhou a seção
  "Explicações das palavras do leilão", com exemplo para testar e a chave para
  desligar; a escolha fica neste aparelho (`argos_glossary` no `localStorage`).

- **2026-10-06** — Acrescentou o bairro à localização resumida dos cards e da
  lista, junto de cidade e estado. Bairro não informado é omitido, sem separador
  vazio; rua e número continuam somente na página do imóvel.

- **2026-10-06** — Incluiu cidade e estado na identificação dos cards e da lista.
  Os cards passaram a apresentar os dois preços maiores na mesma coluna, sem
  destaque duplicado; avaliação igual a uma rodada é indicada sem repetir o
  valor. Os blocos internos compartilham o alinhamento da grade, inclusive com
  títulos, cidades e selos de alturas diferentes.

- **2026-10-06** — Removeu a repetição do preço vigente na linha da rodada,
  nos cards e na lista. O destaque mantém esse valor; as linhas preservam as
  datas, as situações e o preço da outra rodada para comparação.

- **2026-10-06** — Simplificou a listagem para revisão local: identificação por
  tipo e área, endereço completo somente ao abrir o imóvel, preço vigente em
  destaque e rodadas em linhas com data, preço e diferença para a primeira.
  Removeu os comparáveis e a contagem repetida dos cards, preservando o conteúdo
  completo na página do imóvel. Aplicou o padrão visual da LP aos cards, à lista
  e ao botão de salvar, com adaptação para telas pequenas.

- **2026-10-01** — Documentou a rodada de validação visual pela preview do PR,
  com a versão atual da plataforma como referência e o padrão Client-First da
  LP como ponto de partida para os futuros ajustes de interface.

- **2026-10-06** — Corrigiu as falhas observadas na primeira atualização com
  Bright Data. Os três portais agora recebem somente bairro/cidade, nunca uma
  rua disfarçada de bairro; uma fonte bloqueada não descarta comparáveis válidos
  devolvidos pelas outras, mas a referência anterior continua preservada quando
  nenhuma evidência utilizável retorna. A fila passou a excluir também jobs
  legados cujo imóvel representante não está mais ativo, e o relatório de
  cobertura deixou de misturar esses jobs históricos com o trabalho atual. A
  versão `v7` refaz gradualmente os snapshots `v6` afetados, com até metade das
  requisições por região.

- **2026-10-06** — O catálogo passou a abrir com leilões e compra direta juntos.
  O tipo de venda virou um filtro de três opções (Todos, Leilões, Compra
  direta), com Todos como padrão e fora do endereço; `aba=leiloes` e
  `aba=direta` continuam valendo para links antigos. Na relevância, os dois
  tipos são intercalados mantendo a ordem própria de cada um, porque a compra
  direta não tem data e cairia sempre depois de todos os leilões. Rodada e
  modalidade só somem no filtro Compra direta; a coluna de data da lista se
  chama “prazo” quando os dois tipos estão juntos (PD-022).

- **2026-10-06** — Migrou a coleta programada de comparáveis para o Web
  Unlocker gerenciado do Bright Data, limitada a QuintoAndar, ImovelWeb e
  Chaves na Mão. ZAP e Viva Real saíram do coletor ativo e o projeto continua
  responsável pelos parsers, validação, deduplicação, raio de 2 km e gravação.
  A action de referências recebe a chave somente pelo environment `Production`,
  valida a configuração sem imprimi-la e preserva o retrato anterior se o
  provedor ficar indisponível. Uma sonda sem acesso ao banco confirmou anúncios
  válidos nos três portais antes da ativação; referências antigas serão refeitas
  gradualmente sob a versão inicial `v6` da rotina.

- **2026-10-01** — Na conta, eventuais dívidas de condomínio e IPTU aparecem
  como as demais linhas, com o valor desfocado e um cadeado no lugar dele, fora
  do total e com o aviso
  de que pode não haver dívida, à espera da consulta paga (PD-021;
  `LockedDebtRows` recebe `onUnlock` quando o pagamento existir). A quarta aba
  virou “Consultoria”, fechada e “em breve”, com a prévia desfocada do chat.

- **2026-10-01** — A lista de imóveis ganhou filtros pelo que a Caixa informa
  na ficha: "Tem alguém morando?" (desocupado ou ocupado; nada marcado mostra
  todos e tocar de novo desmarca), "Aceita FGTS" e "Aceita financiamento". Ficam na URL (`ocupacao`, `fgts`,
  `financiamento`), aparecem como selos removíveis acima da lista e saem com
  "Limpar". Só passam imóveis em que a Caixa afirma a condição: "não
  informado" nunca conta como desocupado ou aceito. Lógica em
  `frontend/src/listingFilters.js`.

- **2026-10-01** — Voltar de um imóvel devolve a pessoa ao mesmo ponto da
  lista. `ScrollBehavior` passou a guardar a posição de cada entrada do
  histórico (também na `sessionStorage` da guia) e a reaplicá-la enquanto a
  lista cresce, até chegar ao ponto ou a pessoa rolar; a restauração do
  navegador rodava antes de a lista existir e caía no topo. O "← Imóveis" da
  página do imóvel volta no histórico quando a pessoa veio de uma lista nesta
  guia (mesma busca, mesma posição) e mostra "Salvos" ou "Vistos" quando veio
  dessas telas; aberto direto ou em guia nova, continua levando à lista.

- **2026-10-01** — Adotou a logo oficial: casa branca com um ponto, sobre o roxo
  da marca (`#7C3AED`, o mesmo `--accent`). `frontend/public/brand/` guarda o
  original (`argos-logo.png`, 1080×1080, também usado como `og:image`) e o
  símbolo em SVG (`argos-mark.svg`). O selo `.logo` do menu, do login e da tela
  de carregamento usa o símbolo; favicon, ícones do app instalado (192, 512,
  maskable) e o ícone da tela inicial do iPhone foram refeitos a partir dele. O
  favicon anterior ainda era o do Vite. O cache do service worker passou para
  `argos-v3` para trocar os ícones de quem já instalou.

- **2026-10-01** — Ligou a plataforma ao dicionário público do site
  institucional. O menu abre `www.argosleiloes.com.br/dicionario`, enquanto
  acessos antigos a `/dicionario` e aos verbetes no domínio do app redirecionam
  permanentemente para a fonte única no `www`; o app não mantém uma segunda
  cópia do conteúdo nem outro sitemap.

- **2026-10-01** — Corrigiu os comparáveis do ImovelWeb em "Preço na região".
  O portal passou a usar `/propriedades/` nos links, e o filtro antigo
  (`a[href*="imovel"]`) descartava todos os cards como sem link; os seletores
  por classe ainda contavam pedaços do mesmo card como cards (150 para 30
  anúncios). O scraper agora usa `[data-qa="posting PROPERTY"]`, lê o caminho
  em `data-to-posting` e remove parâmetros de rastreio da URL guardada. As
  referências ainda calculadas com a versão anterior serão refeitas uma vez,
  em lotes, pela rotina já agendada, atualizando também as análises afetadas.

- **2026-09-30** — Tornou visível em cada imóvel quem mora lá, FGTS e a rodada
  do leilão. Os catálogos passaram a expor `occupancy` (`occupied`/`vacant`/
  `unknown`), `acceptsFgts` e `acceptsFinancing`, extraídos da ficha oficial da
  Caixa (lendo só esses dois campos, não a ficha inteira). O card ganhou selos
  de ocupação, FGTS e financiamento e, em Leilão SFI, as duas rodadas lado a
  lado; o contador e a página dizem de qual rodada é o prazo e qual já passou,
  em vez de um “Encerrado” genérico. A desocupação sugerida é zero quando a
  Caixa afirma que o imóvel está desocupado. A busca de cidade perdeu o anel de
  foco duplo e ficou com uma borda só. Na mesma entrega: “Quanto você vai pagar”
  passou a começar pelo orçamento total (PD-017), com lance máximo, margem para
  disputar, slider de lance e barra lance/custos/sobra; licitação aberta é
  identificada como “Rodada única”; os cards do grid têm a mesma altura; a
  avaliação vai por último no quadro de preços. Corrigido: salvar de dentro da
  página de um imóvel já analisado gravava o id da análise (hash), não o do
  catálogo, e o imóvel nunca aparecia em Salvos. Ainda: a avaliação subiu para
  o lado do prazo no topo da página, liberando o quadro de preços para as duas
  rodadas; os dois quadros de rodada do card seguem a mesma grade (título,
  situação, preço sem centavos, data e rodapé reservado) e o mesmo tamanho de
  letra; “Carregar mais” deixou de levar a página ao topo, porque mudar só
  `pagina` no endereço não conta mais como tela nova.
  Quando a Caixa publica a 2ª rodada mais cara que a 1ª (o mínimo da 2ª é a
  dívida com as despesas, que pode passar do valor do imóvel), o card mostra
  “a mais” em vermelho e a página explica o motivo; valor inicial acima da
  avaliação passa a aparecer como “acima”, em vez de ficar sem comparação.

- **2026-09-30** — Incluiu a situação oficial dos lances nos imóveis da Caixa,
  sem confundir valor inicial com valor já ofertado. Quando a Caixa ou o
  leiloeiro oficial publica o dado, a página mostra o maior lance, a quantidade
  registrada, a origem e o horário da consulta; zero só aparece quando a fonte
  confirma que ainda não houve lance. Fontes ainda não suportadas permanecem
  sem afirmação. Nenhum nome ou identificador de participante é armazenado.

- **2026-09-29** — Corrigiu a troca de rodada nos Leilões SFI: quando a 2ª
  rodada é a vigente, a página do imóvel agora destaca seu próprio preço e sua
  data, calcula proposta, custos e desconto contra esse valor e identifica a 1ª
  rodada como encerrada, sem combinar o rótulo da segunda com os dados da
  primeira. O catálogo e as análises passam a resolver a rodada vigente a partir
  dos campos oficiais de cada rodada, mesmo quando o preço geral está defasado.

- **2026-09-25** — Restaurou o mapa na página do imóvel ao autorizar somente o
  embed do Google Maps na política de segurança. O cache offline deixa recursos
  externos sob responsabilidade do navegador, em vez de bloquear as fotos da
  Caixa; elas também recebem uma nova tentativa e mostram o espaço neutro, sem
  ícone quebrado, quando a origem continua sem responder.

- **2026-09-25** — Vinculou à conta Google o avanço em “O que fazer agora”: as etapas marcadas em cada imóvel ficam salvas por usuário (nova tabela `user_property_progress`, fechada à API automática do banco) e reaparecem ao voltar ao imóvel em qualquer dispositivo; o progresso guardado antes no navegador é importado uma vez. Salvos e Vistos deixaram de ser espelhados no localStorage em produção — isso evitava que as listas de uma pessoa fossem importadas na conta de outra no mesmo navegador —, “Limpar” em Vistos agora limpa o histórico da conta, e uma falha na importação local não impede mais o carregamento das listas da conta.

- **2026-09-25** — Corrigiu a gravação do perfil de moradia que podia prender uma conta nova na última etapa com erro `422`. A API normaliza representações equivalentes já usadas por clientes Argos sem relaxar cidade e orçamento obrigatórios, e o questionário agora preserva as escolhas e apresenta a orientação específica devolvida pelo servidor.

- **2026-09-25** — Tornou o perfil inicial realmente obrigatório depois do primeiro login: links e buscas não pulam mais cidade, tipo e orçamento, e não há saída para o catálogo antes de salvar as três escolhas. O questionário agora cabe no viewport sem rolagem própria ou da página, inclusive com o autocomplete aberto e em telas móveis; o rótulo “COMPRAR PARA MORAR” também saiu do catálogo.

- **2026-09-25** — Autorizou na política de segurança somente a origem de estilos do Google Identity usada pelo botão oficial de acesso. O login em `app.argosleiloes.com.br` mantém as demais restrições de conteúdo e deixa de bloquear esse recurso no navegador.

- **2026-09-25** — Fechou a API automática do Supabase para todas as tabelas do
  Argos. Catálogo, enriquecimentos, filas operacionais e dados de conta —
  incluindo sessões — agora usam RLS com bloqueio explícito para os papéis de
  navegador; privilégios atuais e padrões também foram removidos desses papéis,
  enquanto backend, ingestão e administração preservam seu acesso servidor a
  servidor. Produção recebeu as migrations de hardening e de sessões; a tabela
  de sessões nasceu vazia, sem privilégios de leitura/escrita para `anon` ou
  `authenticated`, e o advisor de segurança ficou sem alertas.

- **2026-09-25** — Endureceu a autenticação antes da liberação: removeu integralmente o protótipo local de e-mail e senha e adotou Google como única entrada de produção. A sessão saiu do localStorage para um cookie HttpOnly/Secure/SameSite de 12 horas, sem dados pessoais no token; cada dispositivo mantém sua própria sessão revogável, e o logout encerra somente a sessão atual no servidor. API e frontend agora restringem origens, impedem cache de respostas privadas, aplicam limitação de tentativas e cabeçalhos CSP/anti-framing, validam emissor/audiência/identificador do token e descartam credenciais locais antigas. Previews permanecem públicos, com login Google e escritas de conta desativados.

- **2026-09-25** — Consolidou no PR de login a central de conta e a UX mais recente dos filtros. Produção mantém conta, Google e onboarding obrigatórios, enquanto previews abrem o catálogo público e oferecem somente a conta local, sem tentar iniciar Google em domínios temporários não autorizados; o perfil cadastral é salvo na conta sem filtrar resultados, e a busca preserva uma única lateral com autocompletes de cidade/bairro, limite monetário manual lembrado no navegador e controles coerentes com cada tipo de venda. Alterações rápidas de bairro e orçamento passam a compor a URL mais recente sem apagar o filtro anterior.

- **2026-09-25** — Transformou a cidade do cadastro e da edição de preferências em uma busca com sugestões, tolerante a acentos e operável por mouse, toque ou teclado. Substituiu “Ainda não sei” por uma faixa cadastral real “Acima de R$ 1 milhão”, salva no perfil e exibida na central de conta sem ser aplicada automaticamente ao catálogo.

- **2026-09-24** — Tornou a conta obrigatória para acessar qualquer área da plataforma, inclusive catálogo, imóveis por link direto, Salvos, Vistos e previews. Visitantes são encaminhados para Criar conta/Entrar sem carregar o catálogo; depois do acesso retornam ao endereço pretendido, enquanto contas novas concluem primeiro as preferências de moradia. A antiga exploração sem conta foi removida.

- **2026-09-24** — Criou a central de conta do Argos, acessível por um ícone de usuário no lado direito do cabeçalho. A área reúne nome, e-mail, transparência sobre a persistência da conta e as três preferências de moradia já informadas; permite refazer essas escolhas e inclui uma aba de assinatura marcada como “Em breve”, sem sugerir plano ou cobrança ativa.

- **2026-09-24** — Passou a lembrar neste navegador o limite de valor inicial digitado manualmente no catálogo. A primeira visita continua sem limite; depois da primeira alteração, o valor é restaurado e refletido na URL, enquanto limpar o campo ou todos os filtros remove também a preferência local. O valor do questionário permanece apenas cadastral e não alimenta esse filtro.

- **2026-09-24** — Trocou o limite de valor inicial do catálogo por um campo livre com formatação monetária brasileira. Bairro agora usa o mesmo autocomplete acessível de cidade, oferece somente bairros reais do catálogo na cidade escolhida e é limpo quando a cidade muda. A busca ampla e redundante por endereço, bairro ou cidade saiu do topo dos resultados, que passou a reunir total, ordenação e modo de visualização em uma única barra compacta.

- **2026-09-24** — Separou perfil e busca. Cidade, tipo de imóvel e faixa de preço informados no questionário passam a ser dados cadastrais da conta Google, persistidos no banco e nunca aplicados automaticamente ao catálogo. A barra lateral virou um conjunto único de filtros instantâneos, sem a seção “Suas preferências”, ações de salvar/restaurar ou botão de aplicar; cidade agora usa um autocomplete acessível e limitado em vez do seletor nativo extenso. A conta local de e-mail e senha preserva o perfil somente neste navegador enquanto continuar como protótipo.

- **2026-09-24** — Compactou e unificou a barra lateral de filtros: tipo de venda virou um controle segmentado horizontal com explicações no hover, disponibilidade e desconto passaram a usar campos enxutos, rodada e modalidade seguem o mesmo padrão visual das preferências e desaparecem por completo na compra direta. A barra não tem mais rolagem interna; em telas baixas, acompanha a rolagem normal da página.

- **2026-09-24** — Incluiu o ITBI no custo total de imóveis de qualquer município e estado brasileiro. Curitiba e Londrina mantêm as referências municipais revisadas; as demais cidades recebem uma estimativa inicial de 3%, claramente identificada e acompanhada da orientação para confirmar alíquota e base de cálculo na prefeitura. O catálogo agora entrega essa referência mesmo antes do enriquecimento, e a próxima materialização agendada atualizará análises persistidas sob a nova versão da regra.

- **2026-09-24** — Corrigiu a descoberta de previews do fluxo de entrega: o helper agora reconhece o nome real do ambiente criado pela integração Vercel e escolhe somente uma URL pública, ignorando deployments paralelos protegidos por SSO.

- **2026-09-24** — Reuniu toda a filtragem do catálogo na barra lateral esquerda. Tipo de venda, disponibilidade, rodada, modalidade e desconto agora convivem com região, tipo de imóvel e orçamento; o segundo painel expansível sobre os resultados e seu botão foram removidos, inclusive no celular.

- **2026-09-24** — Published the canonical production domain at `www.argosleiloes.com.br`, with the apex domain redirecting permanently to `www`. Registro.br continues to host DNS, Vercel serves the site, and valid automatically renewed Let's Encrypt certificates protect both addresses.

- **2026-09-22** — Alinhou a navegação ao padrão de cabeçalho das aplicações web: marca e seções ficam à esquerda, enquanto perfil e saída ocupam a extremidade direita; em telas estreitas, a navegação passa para uma segunda linha sem apertar as ações da conta.

- **2026-09-22** — Simplificou a entrada de moradia para três escolhas que realmente organizam o catálogo: cidade, tipo de imóvel e faixa de preço inicial. O questionário agora usa cartões grandes e cabe na tela, sem pedir quartos, vagas, prazo de mudança, reserva extra, pagamento ou rotina. A lista única de todos os imóveis abre com as preferências aplicadas e permite remover um filtro, limpar todos ou restaurar o perfil salvo.

- **2026-09-22** — Repaired the account PR preview before release: branch previews now open the public production-backed catalog without onboarding, and the Vercel backend explicitly installs the HTTP transport required by Google token verification so importing the API no longer takes every catalog endpoint down.

- **2026-09-16** — Corrigido o estado após sair da conta: o logout agora leva sempre para `/entrar`, mantendo a tela de login sem o cabeçalho da plataforma mesmo quando havia uma busca ou perfil salvo.

- **2026-09-16** — Retirou o aviso extenso das telas de login e questionário. O preview mantém apenas uma identificação curta nas telas de catálogo, informando o uso de dados reais e o comportamento das ações.

- **2026-09-16** — Added a complete local account prototype with create-account and sign-in modes, required name/e-mail/password/confirmation/terms fields, password visibility control, local session and salted password verifier, followed by a five-step housing questionnaire. Account and questionnaire screens occupy the viewport without application navigation or page scrolling; the questionnaire splits budget from payment and uses persistent previous/next arrows. The preview production-data notice moved from the top layout to a compact floating label. No server authentication or database was added; the adapter boundary is documented for that future integration.

- **2026-09-15** — Removed section numbering from the “O que fazer agora” side guide and closed the numbering gap across the property tabs. The guide now introduces itself once when the buyer reaches the end of the property page, and reaching the end of the official-rules tab completes the corresponding reading step. Renamed the buyer-controlled occupancy reserve to “Desocupação”, placed the comparable evidence before the map, and rebuilt the regional-price summary as a compact, responsive evidence card without the large empty area created by equal-height columns.
- **2026-09-15** — Turned “O que fazer agora” into an accessible collapsible guide on the right, so buyers can consult and update their progress without leaving costs, prices, or documents. Added completed-step percentage and count, retained per-property progress, adapted the panel to a full-width mobile sheet, and removed the generic deposit-to-participate step.
- **2026-09-15** — Simplified “Quanto você vai pagar” around the buyer's own inputs. Removed the ambiguous “Seu limite” benchmark, moved adjustable values ahead of the payment summary, removed persistence and automatic renovation-area copy, and now shows condominium only for apartments or properties explicitly described as part of one; ordinary houses show IPTU alone.
- **2026-09-07** — Gave every property its own address. The app was a single screen with no routes: the URL was never written, `/imovel/923` returned 404, and the browser back button left the product. Added `react-router-dom` with `/`, `/imovel/:id`, `/salvos` and `/vistos`; list filters now live in the query string, so going back from a property restores the same search. Property cards became real anchors — middle-click, cmd-click and "open in new tab" work for free — opening a new tab on desktop and the same tab on touch. Opening a property link no longer waits for the whole catalog; it fetches that one property. Fixed along the way: the service worker cached every navigation under `/`, which would have served a property page to anyone opening the home offline once paths diverged, and its offline fallback was unreachable because `caches.match` returns an always-truthy Promise. A property that left the Caixa catalog now says so instead of showing price and countdown for something no longer for sale.
- **2026-09-07** — Repositioned the product from auction investors to people buying a home to live in. Removed the investor surface (target return, months-to-sale, exit price, capital-gains scenario) and derived "Seu limite" from a fact instead: the offer at which total cost passes the official appraisal. Reframed monthly condo and IPTU as the recurring cost of living there, and renovation as "can I move in already?". Added a next-steps guide whose per-step copy lives in an isolated content file for editorial review. Split the feed into Leilões and Compra direta tabs and made relevance the default order. Applied the plain-language dictionary across the interface and adopted Argos as the visible brand while leaving storage keys and env vars untouched.
- **2026-09-07** — Stopped publishing claims without evidence. The `overdue_iptu` and `overdue_condo` cost lines were emitted with value `0` and the texts "IPTU em dia." and "Sem débito condominial." for every property, because the legal node is disabled — a categorical claim of no debt on no evidence, contradicting PD-001. Those lines are now emitted only when an amount is actually parsed. The hardcoded `{"j": "bad", "f": "good"}` risk verdict no longer ships in the analysis payload, the phantom "risco" table column was removed, and the Feed and Watchlist headers now describe the seven cells their rows actually render.
- **2026-09-05** — Added concise Portuguese product memory for ordinary Claude conversations and a durable product-decision log. Agent instructions now require user-facing changes to keep the current context aligned and accepted long-term choices to be recorded without leaking implementation detail into the product documents.
- **2026-09-05** — Added automatic Vercel cleanup when a PR closes or merges. The workflow paginates ARGOS Preview deployments for the exact branch, verifies the ARGOS project and matching GitHub PR metadata before deletion, and cannot target Production or Luigi's separate Vercel project.
- **2026-09-05** — Made ARGOS Production and Preview deployment URLs public by disabling Vercel Authentication. Public previews still use the production catalog with explicitly enabled writes, currently limited to upserting deterministic property enrichments and prioritizing missing market-reference jobs; future write paths must be reviewed as public production operations.

- **2026-09-05** — Added a conditional production-owner status gate. Gustavo-authored PRs retain the established manual self-merge flow, while every PR from another author requires Gustavo's approving review on the current head commit; any later push resets the status to pending.

- **2026-09-05** — Restored Gustavo's established self-merge release flow while retaining mandatory PRs and backend, frontend, and Vercel checks. Agents must leave merge disabled; Gustavo's manual merge after validation is the explicit production approval because GitHub cannot count an author's review of their own PR.

- **2026-09-05** — Normalized standard Supabase `postgresql://` and legacy `postgres://` connection strings to SQLAlchemy's installed Psycopg 3 dialect, preventing new Vercel services from attempting to import the absent Psycopg 2 driver.

- **2026-09-05** — Migrated the Vercel multi-service configuration from the retired `experimentalServices` model to supported service roots and explicit public rewrites, and normalized the external `/api` prefix before FastAPI routing so newly created Vercel projects can serve the frontend and backend together.

- **2026-09-05** — Added the plain-language Codex/Claude delivery paved road: agents now translate product requests into acceptance criteria, publish and verify branch previews before opening production PRs, and hand off a nontechnical validation checklist. Added shared agent instructions, code ownership and PR evidence templates, a preview URL helper, a visible production-data warning, and an explicit Vercel flag that permits preview writes to the shared production catalog only when intentionally enabled.

- **2026-09-05** — Removed the temporary market-confidence debug panel and its public API payload end to end. The numeric 50/30/20 calculation remains internal, persisted legacy debug data is stripped on read, stale analyses still refresh their low/medium/high level, and the product now exposes only the user-facing confidence classification.
- **2026-09-05** — Replaced bucketed area scoring in market confidence with a continuous, symmetric `smaller area ÷ larger area` similarity for both subject-to-comparable and comparable-group calculations. The audit UI now labels percentages as weights and explains the area formula, both APIs use pipeline v13, and persisted analyses are refreshed under the new rule.
- **2026-09-04** — Corrected confidence scoring for partially enriched properties. Missing coordinates, bedrooms, or type evidence no longer discards an otherwise valid comparable: available dimensions receive their points, missing dimensions receive zero, and incomplete evidence still blocks a high rating. The debug panel now states whether the 2 km radius was applied, legacy v11 results are recalculated on read, and pipeline v12 rematerializes the corrected score.
- **2026-09-04** — Added a temporary market-confidence audit panel below the Market indicators. Both analysis paths now expose the final and raw 100-point scores, the 50/30/20 quantity/similarity/consistency breakdown, eligible-comparable count and radius, plus each high-confidence gate; the UI makes score caps and failed gates explicit, pipeline v11 rematerializes persisted analyses, and detail APIs hydrate legacy results at read time so the panel appears immediately before that refresh completes.
- **2026-09-04** — Corrected the Feed's “encerra em breve” ordering to exclude already-ended listings, prioritize the nearest future deadlines, and place listings without a known date only after dated opportunities.
- **2026-09-04** — Removed the Dashboard and made Feed the product entry point. Rebuilt the financial simulator as a compact four-card desktop summary around an explicit recommended-bid + external-costs = total equation, added auction-floor headroom, automatic-cost tags, edital-sourced commission for auctions/open tenders with an explicit direct-sale exemption, moved persistent multi-item custom expenses into the adjustable § 02.01 controls, and replaced duplicate renovation presets/alternative input with one light-default value synchronized between direct entry and the slider.
- **2026-09-04** — Implemented market-estimate confidence across collection, analysis, persistence, both APIs, and the Market UI. Regional collection now enriches comparable type, bedrooms and coordinates, enforces a 2 km radius and five-result cap when location evidence is available, computes the internal 50/30/20 rule, rematerializes legacy analyses under pipeline v9, and exposes only the low/medium/high level to users.
- **2026-09-03** — Documented the proposed 100-point market-estimate confidence rule based on up to five unique comparables within 2 km, separating sample size, similarity to the auction property, and internal comparable consistency, while recording the current scraper gaps.
- **2026-09-03** — Repaired the failing scheduled workflows. Analysis materialization now widens the legacy enrichment pipeline-version column before writing descriptive version labels, with an explicit PostgreSQL migration and model guard. Caixa detail ingestion now classifies unusable HTTP-200 responses, limits ineffective HTTP-only recovery, and retries only unresolved pages through the already trusted headed-browser session while preserving the date-enrichment health budget for genuine remaining failures.
- **2026-08-29** — Corrected Caixa Venda Direta Online semantics end to end. Direct sales now ingest their matrícula, property facts, payment/expense rules, and generic Caixa sale-rules PDF without requiring a nonexistent property edital; parser boundaries no longer absorb page JavaScript. The UI labels prices, proposals, documents, and costs as a direct sale, explicitly marks edital/lote/praças/leiloeiro/commission as inapplicable, and removes the auctioneer-commission fallback from direct-sale analyses. Also fixed a fresh-browser Dashboard crash caused by comparing absent history/detail IDs.
- **2026-08-29** — Optimized structured edital delivery by excluding its JSON payload from catalog, properties, and dashboard listings and loading it only from the individual property endpoint. The detail screen now preserves those top-level official facts alongside persisted enrichment, reducing routine list payloads without sacrificing the Edital tab.
- **2026-08-29** — Added structured Caixa edital intelligence. Scheduled ingestion now combines each property detail page with a once-per-run parse of its shared official notice, associates Annex II rows by Caixa property number, and persists auction/item IDs, auctioneer contacts, official commission and deadlines, payment methods, IPTU registration, registry office, occupancy, expense rules, and documented regularization alerts. Both APIs expose the rollout-safe JSON payload, official commission feeds the cost calculator, and the responsive Edital tab presents the facts in evidence-based sections.
- **2026-08-29** — Fixed official auction data in the Edital tab. Property details now prefer catalog-backed modality, dates, first/second auction prices, registration number, and document URLs over stale enrichment snapshots; open Caixa tenders show their actual tender date and minimum price, while inapplicable empty judicial fields are omitted. New materialized analyses now retain the same official auction metadata and document links.
- **2026-08-29** — Added official Caixa auction documents to property details. Ingestion now extracts JavaScript-only edital and matrícula PDFs plus the matrícula number, persists them with a rollout-safe migration, exposes them through both APIs, and renders direct download actions before or after analysis.
- **2026-08-29** — Hardened GitHub Actions health: market scraping now stops the Playwright transport cleanly, materially degraded Caixa date enrichment fails the scheduled run, cron avoids the top-of-hour congestion window, action runtimes were upgraded, and pull requests/main now run backend tests plus frontend lint/build CI.
- **2026-08-29** — Expanded Financial Viability with official-description auctioneer commission extraction (and a clearly labeled 5% fallback), a R$ 5,000 eviction reserve, simplified 2025 IRIB-based registry estimates for all 27 UFs, and locally persisted custom costs. The final cost table is read-only except for adding or removing extra costs; investor assumptions are edited in a redesigned scenario panel with condominium, IPTU, eviction, alternative renovation, and sale-price controls. Sale projections no longer deduct a fixed 6%, and users can choose the platform market estimate, the auctioneer appraisal, or a custom sale value.
- **2026-08-17** — Made market-coverage reconciliation idempotent within a run by deduplicating staged neighborhood jobs shared by multiple catalog properties, preventing production unique-key collisions on subsequent hourly runs.
- **2026-08-17** — Normalized persisted expense-reference cities case-insensitively so title-case configuration matches Caixa's uppercase production catalog without creating duplicate city rows.
- **2026-08-17** — Added a production city-expense workflow, explicit PostgreSQL migration, versioned Curitiba/Londrina MVP assumptions, rollout-safe Vercel behavior, and an idempotent importer that rematerializes affected analyses. Backend settings now tolerate unrelated variables in the shared environment file.
- **2026-08-17** — Changed market-reference collection from daily to hourly and added a user-facing estimate of up to 90 minutes when a missing city/type reference is prioritized.
- **2026-08-17** — Added persisted city expense references for recurring-cost estimates. Sourced municipal IPTU rates apply to Caixa appraisal values, condominium medians apply by area only to apartments or explicitly condominium properties, materialized analyses refresh when references change, and users can locally adjust every estimate.
- **2026-08-17** — Added user-estimated condomínio and IPTU inputs to Financial Viability, explicitly noting that Caixa does not provide these recurring amounts in its catalog. Estimates are saved locally, and outstanding debts are no longer misrepresented as monthly charges.
- **2026-08-17** — Made market-reference coverage resumable and catalog-wide. Active city/type combinations now enter a durable fair queue with retry backoff, normalized property types, city baselines before neighborhood refinement, shared exact-neighborhood/city fallback resolution, priority queuing from missing-analysis requests, all-UF scheduled coverage, materialization from city references, operational coverage reporting, and user-friendly pending messaging.

- **2026-08-17** — Fixed the page header while scrolling by removing the application shell's conflicting horizontal scroll container, preserving sticky navigation on desktop and mobile.
- **2026-08-15** — Added a persisted city/type median fallback when an exact neighborhood market reference is unavailable, while continuing to avoid live browsing and invented appraisal-based market estimates.
- **2026-08-15** — Made persisted-reference analysis self-contained in the Vercel function, removing cross-directory worker imports that crashed every production catalog request during module startup.
- **2026-08-15** — Fixed the Vercel serverless bundle to include the shared deterministic analyzer, preventing catalog startup failures after persisted-reference analysis was enabled.
- **2026-08-15** — Enabled on-demand Vercel analyses using only persisted regional price/m² references and their cached comparables; results are deterministically calculated and upserted without web navigation or LLM calls.

Every meaningful change to the project should be recorded here with a brief description.

- **2026-08-12** — Added scheduled analysis materialization after regional market refreshes. Eligible catalog properties are calculated from persisted comparables and stored once in the shared `enrichments` table, allowing the read-only Vercel detail API to serve analysis to every user without running work during page loads.
- **2026-08-12** — Removed the fictitious dashboard activity feed, which referenced out-of-catalog SP properties and a nonexistent active 2ª-praça case. The activity section now renders only when real activity data exists.
- **2026-08-12** — Made Feed facets context-aware: filters with no meaningful choice are hidden, Praça disappears for non-SFI modalities, changing modality clears stale praça state, and Cidade remains independently selectable without requiring Estado. A production audit confirmed no active 2ª-praça listings: all 210 active SFI rows precede their first auction; 89 older SFI rows are removed.
- **2026-08-12** — Repaired the remaining Feed filters: Caixa modalities now expose evidence-based Extrajudicial type and current SFI praça, property type/modality options come from live data, no-date auctions sort last, and the mixed estimated/official discount fallback is labeled accurately as “Desconto disponível”. Unknown future modalities remain unclassified rather than guessed.
- **2026-08-12** — Audited the Feed filters against all 604 production catalog rows. Added data-driven, normalized cascading Estado → Cidade filters that currently expose PR and its 91 cities and automatically support future UFs. Documented remaining contract mismatches in auction type, praça, modality, and no-date sorting for the next iteration.
- **2026-08-12** — Removed the cramped “Ver” action from history rows. The complete row is now the accessible click target, with hover/focus background and a violet edge indicator, freeing space and preventing clipping on smaller screens.
- **2026-08-12** — Improved history-table spacing for monetary data. Bid, appraisal, and estimated-market columns now have dedicated minimum widths, wider gutters, responsive numeric sizing, and a compact desktop/tablet layout that prevents large BRL values from colliding.
- **2026-08-12** — Removed pre-authentication user fiction from the product: personalized greeting, GD avatar, account menu, logout action, fake identity data, and possessive account wording. Watchlist remains explicitly local to the browser and continues to persist without login.
- **2026-08-12** — Changed initial navigation to always open the populated Dashboard instead of restoring a stale Feed screen. The app now waits for catalog and dashboard requests behind an explicit loading state before rendering the first page; explicit URL screen parameters remain supported.
- **2026-08-12** — Fixed guest Watchlist persistence across refreshes. Temporary empty/failed catalog responses no longer erase locally saved property IDs, and malformed local storage safely falls back to an empty list. This local-first behavior is ready for future account synchronization.
- **2026-08-12** — Fixed history analysis statuses and row responsiveness. History rows now load persisted enrichment before deciding whether analysis is pending, distinguish completed analyses without a market reference, and reserve a responsive column that keeps the “Ver” action inside the card.
- **2026-08-12** — Audited and repaired History: entries now hydrate from the live catalog, missing snapshot fields no longer render as undefined/NaN, obsolete ROI was replaced with appraisal and market status, stored data is validated, rows support keyboard navigation, and the mobile grid matches the actual row structure.
- **2026-08-12** — Fixed missing values in the dashboard's latest-property card. Historical entries are now hydrated from the current catalog and persisted enrichment, future history snapshots retain all pricing fields, and genuinely unavailable appraisal/market values render as dashes instead of zero or `undefined%`.
- **2026-08-12** — Marked CSV export consistently as an upcoming feature with a disabled action, inline “Em breve” status, and short availability tooltip.
- **2026-08-12** — Removed the unreliable estimated-average-discount summary from the feed results header. The header now reports only the official average discount derived from auction appraisal data.
- **2026-08-12** — Standardized every BRL amount in the frontend to two decimal places, including whole-number appraisals, market estimates, costs, totals, monthly expenses, and per-square-meter references.
- **2026-08-12** — Disabled automated comparable-market estimates for terrenos, lotes, and glebas. The pipeline no longer extrapolates neighborhood price/m² across land area, the reference worker skips those property types, and stale persisted land estimates are suppressed by the catalog API.
- **2026-08-12** — Made the financial-viability cost table resilient to large monetary values. Value columns now expand responsively, numeric typography scales within safe bounds, and long totals no longer clip at desktop, tablet, or mobile widths.
- **2026-08-12** — Consolidated the duplicate Costs and Financial Viability navigation. Tab 02 is now “Viabilidade financeira”; the old tab 03 was removed, and Edital/Jurídico were renumbered to 03/04.
- **2026-08-12** — Fixed auction dates disappearing after opening a catalog card. Detail enrichment can no longer overwrite valid catalog `endsAt`/auction dates with empty legacy values, keeping countdowns consistent between feed and detail.
- **2026-08-12** — Recalibrated renovation intensity presets to 0% without renovation, 15% light, 50% intermediate, and 100% complete. Percentages now represent only slider intensity; light renovation returned to the area-scaled R$ 8–12k estimate.
- **2026-08-12** — Changed the light-renovation preset to 15% of the property's estimated market value, falling back to official appraisal and then minimum bid when necessary. Land and the “Sem reforma” position remain at zero.
- **2026-08-12** — Corrected the renovation simulator scale: the far-left/default position now means “Sem reforma” and costs R$ 0. The R$ 8–12k light-renovation estimate moved to its own preset at 25%, followed by intermediate and complete scenarios.
- **2026-08-12** — Removed the unpopulated “Dados do leilão” section from property details, including its empty auctioneer, court, process, and registration fields.
- **2026-08-12** — Updated the disabled analysis-export action with a compact sparkle symbol, an inline “Em breve” status, and a short availability tooltip.
- **2026-08-12** — Removed the remaining financial-risk status badges and all user-facing “IA” chips/wording. Market values and discounts are now presented neutrally as estimates without changing their underlying calculations.
- **2026-08-12** — Restored the prominent “Acessar leilão” action on property details. Catalog responses now expose the official listing consistently as `auctionUrl`, with frontend compatibility for the legacy `detailUrl` field.
- **2026-08-12** — Removed legal-risk badges and the paid legal-assistant control from the current UI. Replaced the former premium legal card with a neutral “Em breve” state while keeping the Jurídico tab visible.
- **2026-08-12** — Revised renovation defaults: land now always has zero renovation cost, while houses and apartments start with a light R$ 8–12k allowance scaled by area. Market references now reject probable auction-publicity duplicates and materially mismatched areas. Added an embedded Google Maps location preview and direct link to the market tab.
- **2026-08-10** — Added production-safe analysis capability signaling: the full backend advertises on-demand analysis while the read-only Vercel backend disables the unavailable action. Unanalyzed catalog cards now show explicit pending states and use official discounts for feed ranking. Market-reference scheduled runs now fail visibly when selected work produces no persisted references.
- **2026-08-10** — Hardened comparable-source validation: fixed QuintoAndar listing URLs, rejected generic ImovelWeb links and incomplete/implausible cards before caching, and made Chaves na Mão navigation resilient to never-idle advertising requests. Live checks now distinguish valid sources from Cloudflare-blocked sources.
- **2026-08-10** — Removed Playwright and listing-site scraping from user-triggered analysis. The request path now reads only the persisted neighborhood price/m² reference; a separate daily/manual GitHub Actions worker refreshes up to 10 missing or 90-day-stale regional references.
- **2026-08-10** — Removed fixture seeds from both backends. Added `npm run dev:prod`, which runs the local frontend and full backend against the configured production database, including on-demand analysis and ingestion endpoints.
- **2026-08-09** — Removed the global URL analyzer and replaced catalog market LLM enrichment with a token-free calculator based on the median price/m² of scraped listings, backed by a persisted neighborhood reference. Removed liquidity, occupancy and price-trend features, stopped inventing payment/modality/registration values, made ITBI municipal and source-backed, and only includes commission when the official description states a percentage.

- **2026-08-06** — Added Caixa's official `Valor de avaliação` to the property-detail pricing panel, keeping it distinct from both the 1ª praça/minimum sale price and the AI comparable-market estimate.
- **2026-08-06** — Removed the default 50-page auction-date enrichment cap. Production ingestion now processes every eligible Leilão SFI detail page in the run while retaining one-request-per-second pacing, bounded concurrency, retries, and the consecutive-429 circuit breaker. `--date-limit` remains available for controlled smoke runs.
- **2026-08-06** — Added fresh-session recovery passes for Caixa detail pages that transiently return HTTP 200 without auction content. Only failed URLs are retried after a cooldown, and warnings are emitted only after all recovery passes are exhausted.
- **2026-08-06** — Added Caixa `Licitação Aberta` date ingestion. Its single scheduled date is parsed from the detail page into `first_auction_at`/`endsAt`; unlike Leilão SFI, it does not require separate praça prices to count as successfully refreshed.
- **2026-07-29** — Added a daily/manual GitHub Actions workflow for the Caixa ingestion worker, with isolated staging/production environments, configurable UFs, optional limits/geocoding, Xvfb-backed Chrome, concurrency protection, and failure summaries. Manual runs default to staging, scheduled runs target production, and the worker exits nonzero when any UF fails so scheduled runs cannot report false success.
- **2026-07-29** — Added Caixa auction-date and praça-price ingestion. Leilão SFI detail pages are fetched concurrently with Chrome TLS impersonation; both 1º/2º leilão dates and minimum prices are parsed and cached for 24 hours, independently from appraisal/current CSV price. Failures retry without aborting CSV ingestion, existing databases receive compatibility columns on startup, and catalog cards expose/render both praças plus the next auction as `endsAt`.
- **2026-07-29** — Connected the lightweight Vercel backend to Supabase for read-only `GET /catalog` and `GET /catalog/{id}` endpoints, keeping the heavy ingestion and AI pipeline outside serverless functions.
- **2026-07-29** — Rate-limited Caixa detail-date enrichment after the full PR staging run exposed HTTP 429 responses under burst concurrency. Detail requests now start at most once per second with two in flight and conservative retry backoff; catalog/photo persistence remains independent of date enrichment.
- **2026-08-06** — Capped auction-date enrichment at 50 detail pages per UF/run and added a circuit breaker after three consecutive HTTP 429 responses. Excess work remains retryable on later runs. Temporarily disabled the ingestion cron for controlled production smoke/full imports.
- **2026-08-06** — Completed the controlled production rollout: 10-property smoke run succeeded, followed by a full PR import (711 new, 10 existing, 50 dates enriched, 0 date failures, 248 dates deferred). Enabled daily production ingestion at 08:17 UTC / 05:17 Brasília time.
- **2026-08-06** — Prioritized never-enriched auction dates ahead of TTL refreshes so the 50-page daily cap progresses through the complete catalog fairly.

- **2026-05-14** — Extended `AuctionPropertyResult` with detail objects (`viability`, `marketDetail`, `costs`, `edital`). Created seed data (`backend/data/seed.json`) with 3 demo properties. Frontend now reads all detail tab data from the property object instead of hardcoded values. Removed non-seeded fixture properties (p2, p4, p6, p7, p8). App starts with empty state and populates exclusively from the API.
- **2026-06-22** — Frontend fixes: split `auctionType` into three fields (`auctionType` = Judicial/Extrajudicial, `praca` = 1ª/2ª praça, `modalidade` = Licitação aberta/Venda direta) fixing broken Feed filters. Unified "Dar lance" + "Edital PDF" into single "Acessar leilão" CTA. Removed non-functional buttons (Ver todas, Salvar busca, Abrir no tribunal, Payback). Renamed "IA jurídica" → "Assistente jurídico". Fixed renovation cost slider to use property-specific base from seed costs. Fixed Matrícula field to read from viability features. Implemented real pagination in Feed. Added user avatar dropdown menu. Disabled future-feature buttons (Exportar análise, Exportar CSV, Configurar alertas) with "Em breve" tooltip. Created `FUTURE_FEATURES.md` with specs.
- **2026-05-29** — Demo prep: replaced old mock entries (p1, p3, p5) with 3 real auctions (a1, a2, a3) scraped from Caixa and leilaoimovel.com.br. Added real property photos (`frontend/public/photos/`). Updated `Photo` component to support `photoUrl`. Merged `deploy/vercel-setup` branch (responsive PWA, watchlist, history, card UI overhaul). Enriched market data with real comparables from ImovelWeb, Santamérica, Arbo, Cruciol, Perfeito Imóveis etc. Updated `market` field to reflect real comparable sales (not just appraisal). Backend port is 8000. Added Vercel deployment (`vercel-backend/`). Properties: a1 (Curitiba, score 48, bad deal), a2 (Londrina Jd. Santa Cruz, score 76, decent), a3 (Londrina Farid Libos, score 71, good discount but occupied).
