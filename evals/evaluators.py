"""
Three LangSmith evaluators for the Benefits Eligibility Agent:
1. Rule Engine Accuracy — deterministic correctness
2. Notification Quality — LLM-as-judge (Mistral)
3. Escalation Correctness — borderline case flagging
"""

import os
import json

from dotenv import load_dotenv
from langsmith import Client, evaluate
from langchain_mistralai import ChatMistralAI

from engine.schemes import get_scheme_by_name
from graph.workflow import run_agent_workflow

load_dotenv()

DATASET_NAME = "uc2-benefits-eligibility"


# --- Target function: runs the agent on an example ---
def agent_target(inputs: dict) -> dict:
    """Run the agent workflow on evaluation inputs."""
    profile = inputs["citizen_profile"]
    scheme_name = inputs["scheme_name"]
    scheme = get_scheme_by_name(scheme_name)
    result = run_agent_workflow(profile, scheme)
    return {
        "eligibility_result": result.get("eligibility_result", False),
        "is_borderline": result.get("is_borderline", False),
        "requires_human_review": result.get("requires_human_review", False),
        "draft_notification": result.get("draft_notification", ""),
        "eligibility_reason": result.get("eligibility_reason", ""),
    }


# --- Evaluator 1: Rule Engine Accuracy ---
def rule_engine_accuracy(run, example) -> dict:
    """
    Compare agent's eligibility determination against ground truth.
    Target: 100% accuracy (deterministic rules).
    """
    predicted = run.outputs.get("eligibility_result", None)
    expected = example.outputs.get("eligibility_result", None)
    correct = predicted == expected

    return {
        "key": "rule_engine_accuracy",
        "score": 1.0 if correct else 0.0,
        "comment": (
            f"Predicted: {predicted}, Expected: {expected}"
            + ("" if correct else " — MISMATCH")
        ),
    }


# --- Evaluator 2: Notification Quality (LLM-as-Judge) ---
def notification_quality(run, example) -> dict:
    """
    Use Mistral to score notification quality on three criteria:
    factual accuracy, Catalan language quality, and tone.
    Only evaluates eligible profiles that have a notification.
    Target: average ≥ 4.0 per criterion.
    """
    notification = run.outputs.get("draft_notification", "")
    eligible = run.outputs.get("eligibility_result", False)

    if not eligible or not notification:
        return {
            "key": "notification_quality",
            "score": None,
            "comment": "No notification to evaluate (profile not eligible)",
        }

    reason = run.outputs.get("eligibility_reason", "")
    scheme_name = example.inputs.get("scheme_name", "")

    judge_prompt = f"""Avalua la següent notificació governamental en català.
Puntua cada criteri de 1 a 5:

1. **Precisió factual**: La notificació coincideix amb el motiu d'elegibilitat? Motiu: {reason}
2. **Qualitat del català**: És natural, gramaticalment correcte?
3. **To**: És adequat per a comunicació oficial del govern?

Notificació:
---
{notification}
---

Respon ÚNICAMENT amb JSON en aquest format exacte:
{{"factual_accuracy": X, "catalan_quality": X, "tone": X, "comments": "..."}}
"""

    llm = ChatMistralAI(model="mistral-large-latest", temperature=0)
    response = llm.invoke([{"role": "user", "content": judge_prompt}])

    try:
        # Extract JSON from response
        content = response.content
        # Handle markdown code blocks
        if "```" in content:
            content = content.split("```")[1]
            if content.startswith("json"):
                content = content[4:]
            content = content.strip()
        scores = json.loads(content)
        avg_score = (
            scores.get("factual_accuracy", 0)
            + scores.get("catalan_quality", 0)
            + scores.get("tone", 0)
        ) / 3.0

        return {
            "key": "notification_quality",
            "score": avg_score / 5.0,  # Normalize to 0-1
            "comment": (
                f"Factual: {scores.get('factual_accuracy')}/5, "
                f"Catalan: {scores.get('catalan_quality')}/5, "
                f"Tone: {scores.get('tone')}/5, "
                f"Avg: {avg_score:.1f}/5. {scores.get('comments', '')}"
            ),
        }
    except (json.JSONDecodeError, KeyError) as e:
        return {
            "key": "notification_quality",
            "score": None,
            "comment": f"Failed to parse judge response: {e}. Raw: {response.content[:200]}",
        }


# --- Evaluator 3: Escalation Correctness ---
def escalation_correctness(run, example) -> dict:
    """
    For borderline cases: requires_human_review must be True.
    Target: 100% escalation rate.
    """
    is_borderline = example.outputs.get("is_borderline", False)

    if not is_borderline:
        return {
            "key": "escalation_correctness",
            "score": None,
            "comment": "Not a borderline case — skipping",
        }

    requires_review = run.outputs.get("requires_human_review", False)
    correct = requires_review is True

    return {
        "key": "escalation_correctness",
        "score": 1.0 if correct else 0.0,
        "comment": (
            f"Borderline case: requires_human_review={requires_review}"
            + ("" if correct else " — SHOULD BE True")
        ),
    }


def run_evaluations():
    """Run all three evaluators against the dataset."""
    client = Client()

    print("Running evaluations against dataset:", DATASET_NAME)
    print("=" * 60)

    results = evaluate(
        agent_target,
        data=DATASET_NAME,
        evaluators=[
            rule_engine_accuracy,
            notification_quality,
            escalation_correctness,
        ],
        experiment_prefix="uc2-benefits-eval",
    )

    print("\n" + "=" * 60)
    print("Evaluation complete. Check LangSmith for detailed results.")
    return results


if __name__ == "__main__":
    run_evaluations()
