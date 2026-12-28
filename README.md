# Research Assistant — Multi-Agent Intelligence System (Google ADK)

A multi-agent research assistant that answers questions over a curated corpus of
**AI/ML papers** (RAG) and the **live web** (Tavily), built on **Google's Agent
Development Kit (ADK)**. An orchestrator routes each query, a researcher gathers
evidence, and a reviewer enforces groundedness before the answer is returned —
with full observability and an automated evaluation harness.

Built as the capstone for the Synapse "Master Agentic AI" certification and as an
AI-engineering portfolio project.

---

## Highlights

- **3 collaborating agents** on Gemini 2.5 (Orchestrator, Researcher, Reviewer/QA) with a deterministic control spine.
- **4 communication patterns** (rubric requires 2+): hierarchical delegation, sequential flow, feedback loop, parallel execution.
- **Grounded RAG** over 15 arXiv papers (Vertex `text-embedding-005` → FAISS), with inline citations.
- **Smart routing** — corpus facts → RAG, "latest/2026" → web, mixed → both.
- **Evaluated**: Ragas (faithfulness, answer relevancy, context precision/recall) + deterministic routing accuracy.
- **Observable**: structured per-step metrics plus an Arize Phoenix OpenTelemetry trace UI.
- **Deployable**: FastAPI service, Dockerized for Cloud Run, with a thin Streamlit demo client.

---

## Architecture

```
user query
   │
   ▼
┌──────────────┐  Orchestrator (LlmAgent)
│ Orchestrator │  classifies the query → CORPUS | WEB | BOTH, writes the route to session state
└──────┬───────┘
       ▼              ┌──────── feedback loop (max 2 iterations) ────────┐
┌──────────────┐      │  ┌──────────────┐  Researcher (LlmAgent + tools)  │
│  Researcher  │◀─────┤  │  Researcher  │  rag_search (FAISS) + web_search │
│              │      │  └──────┬───────┘  (run in parallel when BOTH)      │
└──────┬───────┘      │         ▼ draft + sources                          │
       ▼              │  ┌──────────────┐  Reviewer/QA (LlmAgent)           │
┌──────────────┐      │  │  Reviewer/QA │  groundedness + citation check    │
│ Reviewer/QA  │      │  └──────┬───────┘  emits PASS / FAIL verdict        │
└──────┬───────┘      │         ▼                                          │
       ▼              │  ┌──────────────┐  ReviewGate (control node)        │
  final cited         │  │  ReviewGate  │  PASS → stop loop; FAIL → revise  │
  answer              │  └──────────────┘                                  │
                      └──────────────────────────────────────────────────┘
```

**Topology:** `SequentialAgent[ Orchestrator, LoopAgent(max_iterations=2)[ Researcher, Reviewer, ReviewGate ] ]`.

**Communication patterns**
| Pattern | Where |
|---|---|
| Hierarchical delegation | Orchestrator's route drives the Researcher's tool choice via session state |
| Sequential flow | Orchestrate → research → review → finalize (the root `SequentialAgent`) |
| Feedback loop | Reviewer FAIL → Researcher revises (the `LoopAgent`) |
| Parallel execution | Researcher fires `rag_search` + `web_search` concurrently when route is BOTH |

**State** flows through ADK session state (`query_type`, `retrieved_context`,
`draft_answer`, `review_verdict`). The loop exit is **deterministic**: the Reviewer
emits a text PASS/FAIL verdict and a tiny `ReviewGate` control node escalates on
PASS — keeping the stop decision out of the LLM's hands (see
[docs/decisions.md](docs/decisions.md)).

---

## Stack

| Layer | Choice |
|---|---|
| Agent framework | Google ADK (Python) |
| LLM | Gemini 2.5 Flash (agents); Gemini 2.5 Pro (eval judge) |
| Embeddings | Vertex AI `text-embedding-005` (768-dim) |
| Vector store | FAISS (`IndexFlatIP`, on-disk) |
| Web search | Tavily |
| PDF extraction | `pypdf` |
| Serving | FastAPI + Uvicorn → Docker → Cloud Run |
| Demo UI | Streamlit |
| Observability | `ObservabilityPlugin` (ADK) + Arize Phoenix (OpenTelemetry) |
| Evaluation | Ragas (Gemini judge + Vertex embeddings) |

The agent core deliberately avoids LangChain/LlamaIndex to show the RAG
primitives directly. (LangChain appears only as an isolated, eval-only dependency
for Ragas — never in the served app.)

---

## Corpus

15 well-known arXiv papers on transformers, LLMs, RAG, retrieval, agents, and
efficiency (Attention Is All You Need, BERT, GPT-3, RAG, DPR, Chain-of-Thought,
ReAct, Toolformer, LoRA, FlashAttention, Llama 2, Self-RAG, HyDE, Lost in the
Middle, Mixtral). PDFs are reproducible via `scripts/download_corpus.py`
(tracked: [knowledge_base/manifest.json](knowledge_base/manifest.json); the PDFs
themselves are gitignored). Chunked into ~1,140 passages (500-token windows,
50-token overlap) with paper/page metadata for citations.

---

## Setup

**Prerequisites:** Python 3.11+, [`uv`](https://docs.astral.sh/uv/), a
billing-enabled GCP project with Vertex AI enabled, and a Tavily API key.

```bash
# 1. Install dependencies
uv sync

# 2. Authenticate to Google Cloud (Application Default Credentials)
gcloud auth application-default login
gcloud config set project <YOUR_PROJECT_ID>

# 3. Configure environment (.env)
#   GOOGLE_GENAI_USE_VERTEXAI=true
#   GOOGLE_CLOUD_PROJECT=<YOUR_PROJECT_ID>
#   GOOGLE_CLOUD_LOCATION=us-central1
#   TAVILY_API_KEY=<YOUR_TAVILY_KEY>

# 4. Build the corpus + FAISS index
uv run python scripts/download_corpus.py     # fetch the 15 PDFs
uv run python -m src.rag.embedder            # embed → faiss_index/
```

> On Windows, prefix run commands with `PYTHONIOENCODING=utf-8` so paper math
> symbols don't crash the console (`cp1252`).

---

## Usage

```bash
# CLI — streams the live agent trace, prints the cited answer + metrics
uv run python -m src.cli "What is scaled dot-product attention?"

# API — FastAPI service
uv run python -m uvicorn src.main:app --port 8080
#   POST /ask   {"question": "..."}     →  {answer, route, review_verdict, verified, metrics}
#   verified=false means the Reviewer never passed the answer within the
#   revision limit; the UI and CLI show it with an "unverified" warning.
#   Optional "history": [{"question", "answer"}, ...] (up to 3 earlier turns,
#   oldest first) gives follow-ups like "explain more" their context. The API
#   stays stateless; the chat UI sends its last 3 turns automatically.
#   GET  /health

# Demo UI — thin Streamlit chat client over the API (deployed separately, see Deployment)
API_URL=http://localhost:8080 uv run streamlit run ui/app_streamlit.py
```

### Tests

```bash
uv sync --group dev
uv run ruff check .
uv run pytest -q
```

The unit tests mock Gemini, Vertex and Tavily, so they need no GCP credentials,
API keys or FAISS index. They cover the review gate, chunker windowing, the
observability metrics, the search tools, the `/ask` guards and follow-up history
(including the Streamlit UI, via Streamlit's `AppTest`).
[CI](.github/workflows/ci.yml) runs the same lint and tests on every push to
`main` and on every pull request.

---

## Evaluation

The harness ([eval/run_eval.py](eval/run_eval.py)) runs a labeled question set
([eval/dataset.jsonl](eval/dataset.jsonl) — 19 rows: 15 corpus, 2 web, 2 mixed)
through the full pipeline, then measures two things:

1. **RAG answer quality** — for every corpus/mixed question (those with a
   reference answer), four Ragas metrics scored by a Gemini 2.5 Pro judge and
   Vertex embeddings.
2. **Routing accuracy** — deterministic check of the Orchestrator's route vs the
   expected route across **all** rows, including web (live-web answers have no
   stable reference, so we grade their routing rather than their content).

### Results

| Metric | Score | What it measures |
|---|---|---|
| Routing accuracy | **19/19 (100%)** | did the Orchestrator route to the right source? |
| Faithfulness | **0.98** | is every claim grounded in the retrieved context? |
| Answer relevancy | **0.83** | does the answer actually address the question? |
| Context precision | **0.81** | are the retrieved passages relevant / well-ranked? |
| Context recall | **0.93** | did retrieval surface what the reference needs? |

_15 corpus rows scored; judge = `gemini-2.5-pro`, embeddings = `text-embedding-005`._

```bash
uv sync --group eval                          # install eval-only deps
uv run python -m eval.run_eval                # full run (spends Gemini credit)
uv run python -m eval.run_eval --limit 1      # quick smoke
uv run python -m eval.run_eval --skip-ragas   # routing only, no judge calls
```

Full results are written to [eval/results.md](eval/results.md).

---

## Observability

Two complementary layers:

**1. In-process metrics — `ObservabilityPlugin`.** A single ADK `BasePlugin`
attached to the Runner captures, per run: the route decision, every agent/tool
latency (via `perf_counter`), Gemini token counts (prompt/candidates/thinking),
retrieval cosine scores, and the RAG-vs-web tool split. It emits one structured
JSON record per step to `logs/trace-<session>.jsonl` and exposes a `metrics`
dict that the FastAPI app returns with every answer. This is the rubric's
observability requirement and needs no external service.

**2. Trace UI — Arize Phoenix (OpenTelemetry).** Optional, flag-gated, and
self-hosted (no signup). When enabled, the full agent run renders as a trace
waterfall — every agent step, tool call, LLM prompt, and token count — at
`http://localhost:6006`. The Phoenix/OpenInference packages live in the
eval-only dependency group and are lazy-imported, so production and the Cloud Run
image are never affected.

```bash
uv sync --group eval
phoenix serve                                 # terminal 1 — collector + UI at :6006
PHOENIX_ENABLED=true uv run python -m src.cli "How has RAG evolved?"   # terminal 2
```

![Phoenix trace of a multi-agent run](docs/images/phoenix-trace.png)

_A single query traced end-to-end: the `invocation` root fans out to the
`ResearchAssistant` spine → `Orchestrator` (route) → `ResearchReviewLoop` →
`Researcher` (with its `rag_search` tool call) → `Reviewer` → `ReviewGate`, every
span carrying its own latency and token counts._

---

## Deployment

Two Cloud Run services:

- **Chatbot UI (demo):** https://research-assistant-ui-969189630215.us-central1.run.app
  — a thin Streamlit chat client ([ui/](ui/)).
- **API (backend):** https://research-assistant-969189630215.us-central1.run.app
  — FastAPI `/ask` + `/health`. Public, capped at 3 instances, scales to zero when idle.

The API is containerized for **Google Cloud Run** ([Dockerfile](Dockerfile)):
a `uv`-based image built from `uv.lock`, with the prebuilt FAISS index baked in
(corpus PDFs and eval deps excluded). Vertex/Gemini auth comes from the Cloud Run
service identity (ADC) — no keys baked into the image; `gcloud run deploy --source`
uses [.gcloudignore](.gcloudignore) so the gitignored index still uploads. The UI is
a separate, lean image ([ui/Dockerfile](ui/Dockerfile)) that holds no credentials —
it only POSTs to the API via its `API_URL` env var.

Secrets (`TAVILY_API_KEY`, `API_KEY`) live in **Secret Manager**, not in plain env
vars, so they aren't visible in the Cloud Run service config. One-time setup:

```bash
gcloud services enable secretmanager.googleapis.com
printf '%s' '<YOUR_TAVILY_KEY>' | gcloud secrets create tavily-api-key --data-file=-
printf '%s' '<shared-secret>'   | gcloud secrets create api-key --data-file=-

# Let the Cloud Run runtime service account read them
# (default: <PROJECT_NUMBER>-compute@developer.gserviceaccount.com)
for s in tavily-api-key api-key; do
  gcloud secrets add-iam-policy-binding "$s" \
    --member="serviceAccount:<RUNTIME_SERVICE_ACCOUNT>" \
    --role=roles/secretmanager.secretAccessor
done

# To rotate later: add a new version, then redeploy (or deploy with :latest, as below)
# printf '%s' '<new-value>' | gcloud secrets versions add tavily-api-key --data-file=-
```

```bash
# API — deploy to Cloud Run (built in-cloud via Cloud Build)
gcloud run deploy research-assistant --source . --region us-central1 \
  --allow-unauthenticated --memory 1Gi \
  --set-env-vars GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=<id>,GOOGLE_CLOUD_LOCATION=us-central1 \
  --set-secrets TAVILY_API_KEY=tavily-api-key:latest,API_KEY=api-key:latest

# Demo UI — separate lean service that points at the API
gcloud run deploy research-assistant-ui --source ui --region us-central1 \
  --allow-unauthenticated --memory 512Mi \
  --set-env-vars API_URL=https://research-assistant-969189630215.us-central1.run.app \
  --set-secrets API_KEY=api-key:latest
```

`--set-secrets` still exposes each secret to the app as a normal env var, so no code
changes are needed. If a service was previously deployed with these keys as plain env
vars, Cloud Run will refuse to switch the same name to a secret; remove the old ones
first with `--remove-env-vars TAVILY_API_KEY,API_KEY` (API) and
`--remove-env-vars API_KEY` (UI), then redeploy as above.

**Cost guards on `/ask`:** when `API_KEY` is set, callers must send a matching
`X-API-Key` header (the UI does this), so the API can't be called directly to spend
Gemini/Tavily credit. Questions are capped at 1,000 characters, `history` at 3 turns
(each answer trimmed to 1,500 characters before it reaches the model), and `/ask` is
limited to `RATE_LIMIT_PER_MIN` calls per minute per instance (default 10).

---

## Project layout

```
src/
  agents/         orchestrator, researcher, reviewer, review_gate, root agent
  rag/            chunker, embedder, retriever (PDF → Vertex embed → FAISS)
  tools/          rag_search, web_search (ADK tools)
  observability/  ObservabilityPlugin + Phoenix setup
  pipeline.py     run_query() — shared request/response core (API + UI)
  main.py         FastAPI app
  cli.py          live-trace CLI runner
tests/            unit tests (pytest; no LLM or network calls)
eval/             Ragas + routing evaluation harness and dataset
knowledge_base/   corpus manifest (PDFs downloaded via scripts/)
Dockerfile        container image (Cloud Run / local docker build)
docs/             design + decision logs, demo script, deck
```

---

## Documentation

- [docs/cert-capstone-design.md](docs/cert-capstone-design.md) — architecture + rubric mapping
- [docs/decisions.md](docs/decisions.md) — architectural decision log
