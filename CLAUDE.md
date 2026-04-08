# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## What This Is

A proof-of-concept agentic AI system for the **Generalitat de Catalunya** that proactively identifies citizens eligible for social benefits and routes them through a human-in-the-loop caseworker approval workflow. Built as an ESADE MIBA Capstone project with CTTI.

---

## Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run the Streamlit UI (primary entry point for demo)
streamlit run streamlit_app.py

# Run the scheduler only (no UI)
python main.py

# Run LangSmith evaluations
python evals/dataset.py      # Create/upload evaluation dataset
python evals/evaluators.py   # Run the three evaluators

# Test the workflow with a single profile (run after graph/workflow.py is built)
python -c "
from graph.workflow import run_agent_workflow
from data.synthetic_profiles import load_profiles
from engine.schemes import get_active_schemes
profiles = load_profiles()
schemes = get_active_schemes()
result = run_agent_workflow(profiles[0], schemes[0])
print(result)
"
```

---

## Architecture — Neuro-Symbolic Design

**Critical invariant: the LLM does NOT make eligibility decisions. A symbolic rule engine does.**

```
Citizen Profile
      ↓
profile_loader   → field whitelisting (GDPR minimisation)
      ↓
rule_engine      → pure Python, encodes legal criteria → sets eligibility_result
      ↓ (eligible)
notification_drafter → Mistral LLM drafts Catalan notification
      ↓
human_review     → caseworker Approve/Reject (always runs — nothing sends autonomously)
      ↓
audit_logger     → appends to audit_log.json
```

LangGraph manages state transitions. The conditional edge after `rule_engine` routes ineligible profiles directly to `audit_logger`, skipping `notification_drafter`.

---

## Build Order

Build in this sequence to avoid import errors:

1. `.env` and `requirements.txt`
2. `data/synthetic_profiles.json` — 15 synthetic profiles
3. `engine/schemes.py` — scheme registry
4. `engine/rule_engine.py` — eligibility logic (pure Python, no LLM)
5. `utils/langsmith_setup.py` — tracing config
6. `graph/state.py` — `BenefitsAgentState` TypedDict
7. `graph/nodes.py` — five node functions
8. `graph/workflow.py` — LangGraph compilation
9. **Test here with a single profile before continuing**
10. `main.py` — entry point + APScheduler setup
11. `streamlit_app.py` — four-tab UI
12. `evals/dataset.py` — LangSmith dataset upload
13. `evals/evaluators.py` — three evaluators

---

## Key Implementation Details

### Eligibility Rules

**RGC (Renda Garantida de Ciutadania):**
- Income threshold: €664.96/month (single) + €199.49 per additional household member
- Employment: `seeking_work` OR `unable_to_work`
- Residency: ≥ 2 years in Catalonia
- Age: 23–65
- Required fields: `monthly_income`, `household_size`, `employment_status`, `residency_years`, `age`

**Beques Menjador (School Meal Grants):**
- Income threshold: €11,862.12/year (first child) + €2,000 per additional child
- At least one child aged 3–16 enrolled in Catalan public or subsidised school
- Residency: must be in Catalonia
- Required fields: `annual_income`, `num_children`, `children_ages`, `school_enrolled`, `school_type`, `residency_years`

**Borderline rule:** Income within 5% of any threshold → `requires_human_review = True`. In pilot mode, always set `requires_human_review = True`.

### Synthetic Profiles

15 profiles in `data/synthetic_profiles.json` covering: 4 clearly eligible for RGC, 3 clearly not, 2 borderline RGC, 3 eligible for Beques Menjador, 2 not eligible, 1 eligible for both. Each profile has `already_notified: {}` to track per-scheme notification state.

### Scheduler

APScheduler runs `run_eligibility_scan()` every 30 seconds in demo mode (`DEMO_MODE=true`), every 24 hours in production. Skips profiles already notified for a given scheme.

### Streamlit UI Tabs

- **Tab 1 — Live Dashboard:** Scheduler status, real-time scan feed, summary stats
- **Tab 2 — Human Review Queue:** Pending notifications with Approve/Reject buttons
- **Tab 3 — Audit Log:** Full trace table with regulatory notes; CSV export
- **Tab 4 — Simulate New Scheme (Trigger A):** Form to define a new scheme → immediate population scan

### LangSmith Evaluators

Three required evals:
1. **Rule Engine Accuracy** — compare agent output vs ground truth labels; target 100%
2. **Notification Quality** — Mistral-as-judge scoring factual accuracy, Catalan quality, tone (1–5 each); target avg ≥ 4.0
3. **Escalation Correctness** — `requires_human_review = True` for all borderline cases; target 100%

---

## Environment Variables

```
MISTRAL_API_KEY=
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=uc2-benefits-agent
LANGCHAIN_TRACING_V2=true
DEMO_MODE=true
```

---

## Tech Stack

| Component | Technology |
|---|---|
| LLM | Mistral Large (`mistral-large-latest`) — EU-based, GDPR-compliant |
| Agent orchestration | LangGraph |
| Tracing & evals | LangSmith |
| Scheduler | APScheduler |
| UI | Streamlit |
| Language | Python 3.11+ |

In production, Mistral migrates to **AINA** (Generalitat's own Catalan AI model), which is a legal requirement under the Estatut d'Autonomia.

---

## Regulatory Constraints (Shape Code Decisions)

- **EU AI Act Annex III (high-risk):** `human_review` node must always run — no autonomous sends
- **GDPR data minimisation:** `profile_loader` whitelists only scheme-required fields; `fields_accessed` is logged per run
- **GDPR Art. 22 audit trail:** `audit_logger` writes every determination to `audit_log.json` with `regulatory_note` field
- **Catalan language rights:** System prompt must be Catalan-first; never default to Spanish

### Mistral System Prompt

```python
SYSTEM_PROMPT = """
Ets un assistent oficial de la Generalitat de Catalunya.
SEMPRE genera les notificacions en català com a llengua principal.
Mai canviïs a castellà o altres idiomes tret que el ciutadà ho demani explícitament.
...
Signa com a 'Servei de Benestar Social, Generalitat de Catalunya'
No prenguis decisions definitives d'elegibilitat — sempre indica que la resolució final
correspon a un treballador social.
"""
```

### Audit Entry Schema

```python
{
  "profile_id": str,
  "scheme": str,
  "fields_accessed": list,
  "eligibility_result": bool,
  "eligibility_reason": str,
  "rule_triggered": str,
  "notification_generated": bool,
  "human_decision": str,  # "approved" | "rejected" | "pending"
  "timestamp": str,
  "regulatory_note": "EU AI Act Article 22 — human review completed"
}
```
