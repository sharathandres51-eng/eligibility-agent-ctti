"""LangGraph node functions for the Benefits Eligibility Agent."""

import json
import os
from datetime import datetime, timezone

from langchain_mistralai import ChatMistralAI

from langchain_core.messages import SystemMessage, HumanMessage

from engine.rule_engine import evaluate_eligibility
from engine.schemes import get_active_schemes, get_scheme_by_name
from graph.state import BenefitsAgentState

# NOTE: Production deployment requires Catalan-first output (AINA model).
# English used here for POC testing and demo purposes only.
SYSTEM_PROMPT = """
You are an official assistant of the Government of Catalonia.
ALWAYS generate notifications in English for this proof of concept.

Maintain a formal but accessible tone, appropriate for official government communications.
Be clear, concise, and avoid complex legal jargon.
Explain benefits in terms that any citizen can understand.

When drafting an eligibility notification:
1. Greet the citizen by name
2. Explain which benefit they may receive
3. Briefly mention why they appear eligible (without revealing sensitive data)
4. Indicate clear next steps
5. Inform them that a social worker will review and contact them soon
6. Sign as 'Social Welfare Service, Government of Catalonia'

Do not make definitive eligibility decisions — always indicate that the final resolution
is up to a social worker.
"""

AUDIT_LOG_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "audit_log.json")


def profile_loader(state: BenefitsAgentState) -> dict:
    """
    Node 1: Load citizen profile and apply field whitelisting.
    Only extracts the fields required for the target scheme (GDPR data minimisation).
    """
    try:
        profile = state["citizen_profile"]
        scheme_name = state["scheme_name"]
        scheme = get_scheme_by_name(scheme_name)

        required_fields = scheme["required_fields"]
        filtered_profile = {
            field: profile[field]
            for field in required_fields
            if field in profile
        }
        # Always include id and name for notification personalisation
        filtered_profile["id"] = profile.get("id", "unknown")
        filtered_profile["name"] = profile.get("name", "Ciutadà/ana")

        return {
            "citizen_profile": filtered_profile,
            "fields_accessed": required_fields,
            "error": None,
        }
    except Exception as e:
        return {"error": str(e)}


def rule_engine(state: BenefitsAgentState) -> dict:
    """
    Node 2: Pure Python rule evaluation — no LLM call.
    Evaluates citizen profile against scheme-specific eligibility rules.
    """
    try:
        if state.get("error"):
            return {}

        scheme = get_scheme_by_name(state["scheme_name"])
        result = evaluate_eligibility(state["citizen_profile"], scheme)

        return {
            "eligibility_result": result["eligibility_result"],
            "eligibility_reason": result["eligibility_reason"],
            "confidence": result["confidence"],
            "requires_human_review": result["requires_human_review"],
            "is_borderline": result["is_borderline"],
        }
    except Exception as e:
        return {"error": str(e)}


def notification_drafter(state: BenefitsAgentState) -> dict:
    """
    Node 3: Draft a personalised Catalan notification using Mistral.
    Only runs when eligibility_result is True.
    """
    try:
        if state.get("error"):
            return {}

        profile = state["citizen_profile"]
        scheme_name = state["scheme_name"]
        scheme = get_scheme_by_name(scheme_name)
        reason = state["eligibility_reason"]

        # NOTE: Production deployment requires Catalan-first output (AINA model).
        # English used here for POC testing and demo purposes only.
        user_prompt = (
            f"Draft a notification for {profile.get('name', 'Citizen')} "
            f"(ID: {profile.get('id', 'N/A')}) informing them that they may be eligible "
            f"for the '{scheme['display_name']}' programme.\n\n"
            f"Eligibility reason: {reason}\n\n"
            f"Programme description: {scheme['description']}"
        )

        llm = ChatMistralAI(model="mistral-large-latest", temperature=0.3)
        response = llm.invoke([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ])

        return {"draft_notification": response.content}
    except Exception as e:
        return {
            "draft_notification": "",
            "error": f"Notification drafting failed: {e}",
        }


def human_review(state: BenefitsAgentState) -> dict:
    """
    Node 4: Human review checkpoint.
    In automated/scheduler mode, sets decision to 'pending' for the Streamlit queue.
    In Streamlit, the UI handles approve/reject interactively.
    """
    # Default to pending — Streamlit UI or caseworker will update this
    return {"human_decision": state.get("human_decision", "pending")}


def scheme_selector_node(state: BenefitsAgentState) -> dict:
    """
    LLM reasons about which benefit schemes are worth investigating
    for this citizen. Does NOT make eligibility decisions — that is
    the rule engine's job. This is intelligent pre-filtering only.
    NOTE: Production requires Catalan output via AINA model.
    """
    profile = state["citizen_profile"]
    all_schemes = [s["name"] for s in get_active_schemes()]

    llm = ChatMistralAI(model="mistral-large-latest", temperature=0.2)

    system_prompt = """You are an eligibility screening agent for the Government
of Catalonia. Given basic information about a citizen, determine which benefit
programmes are worth investigating further.

Be conservative — include a scheme if there is any reasonable chance of
eligibility. It is better to check too many than to miss an eligible citizen.

Respond ONLY with valid JSON in this exact format:
{"selected_schemes": ["scheme1", "scheme2"], "reasoning": "brief explanation"}"""

    human_prompt = f"""
Citizen Profile:
- Age: {profile.get('age', 'unknown')}
- Monthly Income: €{profile.get('monthly_income', 'unknown')}
- Annual Income: €{profile.get('annual_income', 'unknown')}
- Household Size: {profile.get('household_size', 'unknown')}
- Employment Status: {profile.get('employment_status', 'unknown')}
- Number of Children: {profile.get('num_children', 0)}
- Children Ages: {profile.get('children_ages', [])}
- Residency Years in Catalonia: {profile.get('residency_years', 'unknown')}

Available Benefit Programmes: {all_schemes}

Which programmes are worth investigating for this citizen? Respond in JSON.
"""

    response = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    try:
        # Mistral often wraps JSON in markdown code fences — strip them
        content = response.content.strip()
        if content.startswith("```"):
            content = content.split("\n", 1)[1]  # remove ```json line
            content = content.rsplit("```", 1)[0]  # remove closing ```
        result = json.loads(content.strip())
        selected = result.get("selected_schemes", all_schemes)
        reasoning = result.get("reasoning", "No reasoning provided")
    except (json.JSONDecodeError, IndexError):
        # Fallback: check all schemes if LLM response is malformed
        selected = all_schemes
        reasoning = "Fallback: checking all schemes due to parsing error"

    return {
        "selected_schemes": selected,
        "scheme_selection_reasoning": reasoning,
    }


def caseworker_explanation_node(state: BenefitsAgentState) -> dict:
    """
    Generates a plain-English explanation for the caseworker.
    This is distinct from the citizen notification — it is technical,
    references specific rules, and flags uncertainty.
    NOTE: Production requires Catalan output via AINA model.
    """
    llm = ChatMistralAI(model="mistral-large-latest", temperature=0.2)

    system_prompt = """You are a technical assistant for social workers at the
Government of Catalonia. Generate a clear, professional explanation of an
eligibility determination for a caseworker to review.

Be concise (2-3 sentences). Be specific about which rules triggered.
Flag any uncertainty clearly. Use plain English that a non-technical
caseworker can understand."""

    human_prompt = f"""
Benefit Programme: {state['scheme_name']}
Eligibility Result: {"ELIGIBLE" if state.get('eligibility_result') else "NOT ELIGIBLE"}
Rule Triggered: {state.get('eligibility_reason', '')}
Reason: {state.get('eligibility_reason', '')}
Data Fields Used: {', '.join(state.get('fields_accessed', []))}
Confidence: {state.get('confidence', 0.0)}
Requires Human Review: {state.get('requires_human_review', True)}
Borderline Case: {state.get('confidence', 1.0) < 0.9}

Generate a caseworker explanation for this determination.
"""

    response = llm.invoke([
        SystemMessage(content=system_prompt),
        HumanMessage(content=human_prompt),
    ])

    return {"caseworker_explanation": response.content}


def audit_logger(state: BenefitsAgentState) -> dict:
    """
    Node 5: Create structured audit entry and persist to audit_log.json.
    """
    audit_entry = {
        "profile_id": state["citizen_profile"].get("id", "unknown"),
        "scheme": state["scheme_name"],
        "fields_accessed": state.get("fields_accessed", []),
        "eligibility_result": state.get("eligibility_result", False),
        "eligibility_reason": state.get("eligibility_reason", ""),
        "is_borderline": state.get("is_borderline", False),
        "caseworker_explanation": state.get("caseworker_explanation", ""),
        "notification_generated": bool(state.get("draft_notification")),
        "human_decision": state.get("human_decision", "pending"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "regulatory_note": (
            "EU AI Act Article 22 — human review completed"
            if state.get("human_decision") in ("approved", "rejected")
            else "EU AI Act Article 22 — human review pending"
        ),
        "error": state.get("error"),
    }

    # Persist to file
    try:
        log_path = os.path.normpath(AUDIT_LOG_PATH)
        if os.path.exists(log_path):
            with open(log_path, "r") as f:
                log = json.load(f)
        else:
            log = []
        log.append(audit_entry)
        with open(log_path, "w") as f:
            json.dump(log, f, indent=2, ensure_ascii=False)
    except Exception as e:
        audit_entry["_persist_error"] = str(e)

    return {"audit_entry": audit_entry}
