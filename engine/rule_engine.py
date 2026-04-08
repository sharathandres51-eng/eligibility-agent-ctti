"""
Pure Python rule engine for benefit eligibility determination.
No LLM calls — this encodes the exact legal criteria for each scheme.
"""

import os


def evaluate_eligibility(profile: dict, scheme: dict) -> dict:
    """
    Evaluate a citizen profile against a scheme's eligibility rules.

    Returns dict with:
        eligibility_result: bool
        eligibility_reason: str
        confidence: float (1.0 for clear cases, 0.5-0.99 for borderline)
        requires_human_review: bool
        is_borderline: bool
    """
    scheme_name = scheme["name"]

    if scheme_name == "RGC":
        return _evaluate_rgc(profile, scheme)
    elif scheme_name == "Beques Menjador":
        return _evaluate_beques_menjador(profile, scheme)
    else:
        return {
            "eligibility_result": False,
            "eligibility_reason": f"No rule engine defined for scheme: {scheme_name}",
            "confidence": 1.0,
            "requires_human_review": True,
            "is_borderline": False,
        }


def _evaluate_rgc(profile: dict, scheme: dict) -> dict:
    """Evaluate eligibility for Renda Garantida de Ciutadania."""
    reasons = []

    # Age check: 23-65
    age = profile.get("age", 0)
    if age < scheme["min_age"] or age > scheme["max_age"]:
        reasons.append(
            f"Edat {age} fora del rang requerit ({scheme['min_age']}-{scheme['max_age']})"
        )

    # Residency check: >= 2 years
    residency = profile.get("residency_years", 0)
    if residency < scheme["min_residency_years"]:
        reasons.append(
            f"Residència de {residency} anys insuficient (mínim {scheme['min_residency_years']})"
        )

    # Employment status check
    employment = profile.get("employment_status", "")
    if employment not in scheme["valid_employment_statuses"]:
        reasons.append(
            f"Situació laboral '{employment}' no qualifica "
            f"(requerit: {', '.join(scheme['valid_employment_statuses'])})"
        )

    # Income check
    household_size = profile.get("household_size", 1)
    income_threshold = scheme["base_income_threshold"] + (
        scheme["additional_member_amount"] * max(0, household_size - 1)
    )
    monthly_income = profile.get("monthly_income", 0)

    if monthly_income >= income_threshold:
        reasons.append(
            f"Ingressos mensuals €{monthly_income:.2f} superen el llindar "
            f"€{income_threshold:.2f} per a unitat familiar de {household_size}"
        )

    # If any disqualifying reason, not eligible
    if reasons:
        return {
            "eligibility_result": False,
            "eligibility_reason": "; ".join(reasons),
            "confidence": 1.0,
            "requires_human_review": _always_human_review(),
            "is_borderline": False,
        }

    # Eligible — check if borderline
    income_ratio = monthly_income / income_threshold
    is_borderline = income_ratio >= (1 - scheme["borderline_pct"])

    return {
        "eligibility_result": True,
        "eligibility_reason": (
            f"Compleix tots els criteris RGC: edat {age}, residència {residency} anys, "
            f"situació laboral '{employment}', ingressos €{monthly_income:.2f}/mes "
            f"(llindar €{income_threshold:.2f})"
        ),
        "confidence": 0.75 if is_borderline else 1.0,
        "requires_human_review": True if is_borderline else _always_human_review(),
        "is_borderline": is_borderline,
    }


def _evaluate_beques_menjador(profile: dict, scheme: dict) -> dict:
    """Evaluate eligibility for Beques Menjador Escolar."""
    reasons = []

    # Residency check
    residency = profile.get("residency_years", 0)
    if residency < scheme["min_residency_years"]:
        reasons.append(
            f"Residència de {residency} anys insuficient (mínim {scheme['min_residency_years']})"
        )

    # Must have children
    num_children = profile.get("num_children", 0)
    if num_children == 0:
        reasons.append("No té fills registrats")

    # School enrollment check
    if not profile.get("school_enrolled", False):
        reasons.append("Cap fill matriculat a escola")

    # School type check
    school_type = profile.get("school_type", "none")
    if school_type not in scheme["valid_school_types"]:
        reasons.append(
            f"Tipus d'escola '{school_type}' no qualifica "
            f"(requerit: {', '.join(scheme['valid_school_types'])})"
        )

    # Children age check: at least one child aged 3-16
    children_ages = profile.get("children_ages", [])
    eligible_children = [
        age
        for age in children_ages
        if scheme["min_child_age"] <= age <= scheme["max_child_age"]
    ]
    if not eligible_children:
        reasons.append(
            f"Cap fill en edat elegible ({scheme['min_child_age']}-{scheme['max_child_age']} anys). "
            f"Edats actuals: {children_ages}"
        )

    # Income check
    income_threshold = scheme["base_income_threshold"] + (
        scheme["additional_child_amount"] * max(0, num_children - 1)
    )
    annual_income = profile.get("annual_income", 0)

    if annual_income >= income_threshold:
        reasons.append(
            f"Ingressos anuals €{annual_income:.2f} superen el llindar "
            f"€{income_threshold:.2f} per a {num_children} fill(s)"
        )

    # If any disqualifying reason, not eligible
    if reasons:
        return {
            "eligibility_result": False,
            "eligibility_reason": "; ".join(reasons),
            "confidence": 1.0,
            "requires_human_review": _always_human_review(),
            "is_borderline": False,
        }

    # Eligible — check if borderline
    income_ratio = annual_income / income_threshold
    is_borderline = income_ratio >= (1 - scheme["borderline_pct"])

    return {
        "eligibility_result": True,
        "eligibility_reason": (
            f"Compleix tots els criteris Beques Menjador: {len(eligible_children)} fill(s) "
            f"en edat elegible, escola {school_type}, ingressos €{annual_income:.2f}/any "
            f"(llindar €{income_threshold:.2f})"
        ),
        "confidence": 0.75 if is_borderline else 1.0,
        "requires_human_review": True if is_borderline else _always_human_review(),
        "is_borderline": is_borderline,
    }


def _always_human_review() -> bool:
    """In pilot/demo mode, all cases require human review."""
    return os.getenv("DEMO_MODE", "true").lower() == "true"
