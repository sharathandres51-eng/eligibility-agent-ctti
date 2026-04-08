"""LangGraph node functions for the Benefits Eligibility Agent."""

import json
import os
from datetime import datetime, timezone

from langchain_mistralai import ChatMistralAI

from engine.rule_engine import evaluate_eligibility
from engine.schemes import get_scheme_by_name
from graph.state import BenefitsAgentState

SYSTEM_PROMPT = """
Ets un assistent oficial de la Generalitat de Catalunya.
SEMPRE genera les notificacions en català com a llengua principal.
Mai canviïs a castellà o altres idiomes tret que el ciutadà ho demani explícitament.

Mantén un to formal però accessible, apropiat per a comunicacions oficials del govern.
Sigues clar, concís i evita el jargó legal complex.
Explica els beneficis en termes que qualsevol ciutadà pugui entendre.

Quan redactis una notificació d'elegibilitat:
1. Saluda el ciutadà pel nom
2. Explica quin benefici podria rebre
3. Menciona breument per què sembla elegible (sense revelar dades sensibles)
4. Indica els propers passos clars
5. Informa que un treballador social revisarà i contactarà aviat
6. Signa com a 'Servei de Benestar Social, Generalitat de Catalunya'

No prenguis decisions definitives d'elegibilitat — sempre indica que la resolució final
correspon a un treballador social.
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

        user_prompt = (
            f"Redacta una notificació per a {profile.get('name', 'Ciutadà/ana')} "
            f"(ID: {profile.get('id', 'N/A')}) informant-lo/la que pot ser elegible "
            f"per al programa '{scheme['display_name']}'.\n\n"
            f"Motiu d'elegibilitat: {reason}\n\n"
            f"Descripció del programa: {scheme['description']}"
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
