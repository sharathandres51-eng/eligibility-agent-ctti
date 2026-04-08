"""
Scheme registry for Catalan social benefit programmes.
Each scheme defines its eligibility parameters and the citizen profile fields
required to evaluate it (GDPR data minimisation).
"""

SCHEMES = [
    {
        "name": "RGC",
        "display_name": "Renda Garantida de Ciutadania",
        "description": "Programa de renda mínima garantida de Catalunya",
        "base_income_threshold": 664.96,  # €/month for single person
        "additional_member_amount": 199.49,  # €/month per extra household member
        "income_period": "monthly",
        "min_residency_years": 2,
        "min_age": 23,
        "max_age": 65,
        "valid_employment_statuses": ["seeking_work", "unable_to_work"],
        "borderline_pct": 0.05,  # 5% threshold for borderline flagging
        "required_fields": [
            "monthly_income",
            "household_size",
            "employment_status",
            "residency_years",
            "age",
        ],
    },
    {
        "name": "Beques Menjador",
        "display_name": "Beques Menjador Escolar",
        "description": "Ajuts per al menjador escolar per a famílies amb rendes baixes",
        "base_income_threshold": 11862.12,  # €/year for first child
        "additional_child_amount": 2000.00,  # €/year per extra child
        "income_period": "annual",
        "min_child_age": 3,
        "max_child_age": 16,
        "valid_school_types": ["public", "subsidised"],
        "min_residency_years": 1,  # must be resident
        "borderline_pct": 0.05,
        "required_fields": [
            "annual_income",
            "num_children",
            "children_ages",
            "school_enrolled",
            "school_type",
            "residency_years",
        ],
    },
]


def get_active_schemes():
    """Return all currently active benefit schemes."""
    return SCHEMES


def get_scheme_by_name(name: str) -> dict:
    """Look up a scheme by its short name."""
    for scheme in SCHEMES:
        if scheme["name"] == name:
            return scheme
    raise ValueError(f"Unknown scheme: {name}")
