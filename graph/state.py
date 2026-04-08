"""LangGraph state schema for the Benefits Eligibility Agent."""

from typing import TypedDict, Optional, List


class BenefitsAgentState(TypedDict):
    citizen_profile: dict
    scheme_name: str
    fields_accessed: List[str]
    eligibility_result: bool
    eligibility_reason: str
    confidence: float
    requires_human_review: bool
    is_borderline: bool
    draft_notification: str
    human_decision: Optional[str]  # "approved" or "rejected"
    audit_entry: dict
    error: Optional[str]
