# Proactive Benefits Eligibility Agent

Built for the **Generalitat de Catalunya** (via CTTI) as a pilot for the Capstone project which is part of the Master in Business Analytics at ESADE.

The system scans citizen profiles, identifies who qualifies for social benefits, and routes eligible cases through a caseworker approval workflow. Nothing sends automatically — a human always decides.

## Why this exists

Catalonia's social services are reactive: citizens must discover and apply for benefits themselves. Many eligible people never apply because they don't know what's available. This agent flips the model — the government finds *you*.

## How it works

The agent uses a **neuro-symbolic** architecture. The LLM handles reasoning and language tasks; a pure Python rule engine makes all eligibility decisions. This separation is deliberate — it satisfies EU AI Act requirements for explainability and keeps legal criteria auditable.

### System flow

```
                         ┌─────────────────────┐
                         │   Citizen Profiles   │
                         │ (synthetic_profiles) │
                         └──────────┬──────────┘
                                    │
                                    ▼
                    ┌───────────────────────────────┐
                    │      SCHEME SELECTOR          │
                    │  LLM reasons about which      │
                    │  benefit schemes are worth     │  ◄── Mistral LLM call #1
                    │  investigating for this        │      (1 per citizen)
                    │  citizen                       │
                    └───────────────┬───────────────┘
                                    │
                         selected_schemes[]
                                    │
                    ┌───────────────▼───────────────┐
          ┌─────── │   FOR EACH selected scheme:    │ ───────┐
          │        └───────────────────────────────┘         │
          │                                                   │
          ▼                                                   │
┌─────────────────┐                                          │
│ PROFILE LOADER  │  Whitelist only fields needed            │
│                 │  for this scheme (GDPR)                  │
└────────┬────────┘                                          │
         │                                                    │
         ▼                                                    │
┌─────────────────┐                                          │
│  RULE ENGINE    │  Pure Python. No LLM.                    │
│                 │  Checks income thresholds,               │
│                 │  age, residency, etc.                    │
│                 │  Sets eligibility_result                 │
└────────┬────────┘                                          │
         │                                                    │
         ▼                                                    │
┌─────────────────────────┐                                  │
│ CASEWORKER EXPLANATION  │                                  │
│ LLM generates a plain   │  ◄── Mistral LLM call #2       │
│ English explanation of   │      (1 per scheme check)       │
│ the determination for    │                                  │
│ the caseworker           │                                  │
└────────┬────────────────┘                                  │
         │                                                    │
    ┌────┴────┐                                              │
    │eligible?│                                              │
    └┬───────┬┘                                              │
     │       │                                               │
   Yes       No ──────────────────────────┐                  │
     │                                     │                  │
     ▼                                     │                  │
┌──────────────────────┐                   │                  │
│ NOTIFICATION DRAFTER │                   │                  │
│ LLM drafts citizen   │ ◄── LLM #3      │                  │
│ notification letter  │    (eligible      │                  │
└──────────┬───────────┘     only)         │                  │
           │                               │                  │
           ▼                               │                  │
┌──────────────────┐                       │                  │
│  HUMAN REVIEW    │                       │                  │
│  Caseworker sees │                       │                  │
│  explanation +   │                       │                  │
│  draft, then     │                       │                  │
│  Approve/Reject  │                       │                  │
└──────────┬───────┘                       │                  │
           │                               │                  │
           ▼                               ▼                  │
   ┌───────────────────────────────────────────┐             │
   │            AUDIT LOGGER                    │             │
   │  Writes full trace to audit_log.json       │             │
   │  Fields accessed, determination, decision, │             │
   │  caseworker explanation, regulatory note    │             │
   └───────────────────────────────────────────┘             │
                                                              │
          └──────────── next scheme ──────────────────────────┘
```

### What each LLM call does

| # | Node | Task | Runs when |
|---|---|---|---|
| 1 | Scheme Selector | Decides which benefit programmes to check for a citizen | Once per citizen |
| 2 | Caseworker Explanation | Summarises the rule engine's decision in plain English for the reviewer | Every scheme check |
| 3 | Notification Drafter | Writes a personalised letter to the citizen about their potential eligibility | Only when eligible |

The scheme selector is advisory — if it makes a bad call, the rule engine just returns "not eligible" downstream. The LLM never decides eligibility.

## Project structure

```
├── data/
│   ├── synthetic_profiles.json   # 15 test citizens with ground truth labels
│   └── audit_log.json            # Written at runtime
├── engine/
│   ├── schemes.py                # Scheme registry (RGC, Beques Menjador)
│   └── rule_engine.py            # Eligibility rules — pure Python, no LLM
├── graph/
│   ├── state.py                  # LangGraph state schema (TypedDict)
│   ├── nodes.py                  # All node functions (6 nodes)
│   └── workflow.py               # Graph compilation + entry points
├── evals/
│   ├── dataset.py                # LangSmith dataset upload
│   └── evaluators.py             # 3 evaluators: accuracy, quality, escalation
├── utils/
│   └── langsmith_setup.py        # Tracing config
├── main.py                       # Scheduler entry point (APScheduler)
├── streamlit_app.py              # Four-tab UI
└── requirements.txt
```

## Benefit schemes

**RGC (Renda Garantida de Ciutadania)** — Catalonia's guaranteed minimum income.
- Income < €664.96/month (single) + €199.49 per additional household member
- Age 23–65, residency >= 2 years, seeking work or unable to work

**Beques Menjador** — School meal grants for low-income families.
- Income < €11,862.12/year (first child) + €2,000 per additional child
- At least one child aged 3–16 in a public or subsidised school

Income within 5% of any threshold flags the case as borderline with reduced confidence, requiring closer human review.

## Running it

### Setup

```bash
pip install -r requirements.txt
```

Create a `.env` file:

```
MISTRAL_API_KEY=your_key_here
LANGSMITH_API_KEY=your_key_here
LANGSMITH_PROJECT=uc2-benefits-agent
LANGCHAIN_TRACING_V2=true
DEMO_MODE=true
```

### Streamlit UI (main demo)

```bash
streamlit run streamlit_app.py
```

Four tabs:
- **Live Dashboard** — Run scans, see agent reasoning about scheme selection, view results
- **Human Review Queue** — Caseworker explanation + draft notification with Approve/Reject
- **Audit Log** — Full regulatory trace table with CSV export
- **Simulate New Scheme** — Define a custom scheme and scan the population immediately

### Scheduler only (no UI)

```bash
python main.py
```

Runs `run_eligibility_scan()` every 30 seconds in demo mode, every 24 hours in production.

### Evaluations

```bash
python evals/dataset.py       # Upload ground truth to LangSmith
python evals/evaluators.py    # Run 3 evaluators
```

Evaluators:
1. **Rule Engine Accuracy** — Agent output vs ground truth labels (target: 100%)
2. **Notification Quality** — Mistral-as-judge on factual accuracy, language, tone (target: avg >= 4/5)
3. **Escalation Correctness** — All borderline cases must have `requires_human_review=True` (target: 100%)

## Regulatory constraints

These aren't optional nice-to-haves — they shaped the architecture.

- **EU AI Act Annex III**: This is a high-risk system. The `human_review` node always runs. Nothing sends without caseworker approval.
- **GDPR data minimisation**: `profile_loader` whitelists only the fields each scheme needs. `fields_accessed` is logged per run.
- **GDPR Art. 22 audit trail**: Every determination writes to `audit_log.json` with a `regulatory_note` field.
- **Catalan language rights**: Production deployment requires Catalan-first output via the AINA model. English is used in this POC for testing convenience.

## Tech stack

| Component | Technology |
|---|---|
| LLM | Mistral Large (EU-hosted, GDPR-compliant) |
| Orchestration | LangGraph |
| Tracing & evals | LangSmith |
| Scheduler | APScheduler |
| UI | Streamlit |
| Language | Python 3.11+ |

In production, Mistral would be replaced by **AINA** (Generalitat's own Catalan language model).
