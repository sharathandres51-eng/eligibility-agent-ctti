"""
Creates LangSmith evaluation dataset from synthetic profiles with ground truth labels.
"""

import json
import os

from langsmith import Client
from dotenv import load_dotenv

load_dotenv()

PROFILES_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "synthetic_profiles.json")
DATASET_NAME = "uc2-benefits-eligibility"


def build_examples() -> list:
    """Build evaluation examples from synthetic profiles."""
    with open(PROFILES_PATH, "r") as f:
        profiles = json.load(f)

    examples = []
    scheme_map = {"rgc": "RGC", "beques_menjador": "Beques Menjador"}

    for profile in profiles:
        ground_truth = profile.get("_ground_truth", {})
        category = profile.get("_profile_category", "")

        for gt_key, scheme_name in scheme_map.items():
            expected_eligible = ground_truth.get(gt_key, False)
            is_borderline = "borderline" in category and gt_key in category

            examples.append({
                "inputs": {
                    "citizen_profile": {
                        k: v
                        for k, v in profile.items()
                        if not k.startswith("_")
                    },
                    "scheme_name": scheme_name,
                },
                "outputs": {
                    "eligibility_result": expected_eligible,
                    "is_borderline": is_borderline,
                    "profile_category": category,
                },
            })

    return examples


def create_dataset():
    """Upload evaluation dataset to LangSmith."""
    client = Client()

    # Delete existing dataset if present
    try:
        existing = client.read_dataset(dataset_name=DATASET_NAME)
        client.delete_dataset(dataset_id=existing.id)
        print(f"Deleted existing dataset '{DATASET_NAME}'")
    except Exception:
        pass

    dataset = client.create_dataset(
        dataset_name=DATASET_NAME,
        description="Synthetic citizen profiles with ground truth eligibility labels for RGC and Beques Menjador",
    )

    examples = build_examples()
    for ex in examples:
        client.create_example(
            inputs=ex["inputs"],
            outputs=ex["outputs"],
            dataset_id=dataset.id,
        )

    print(f"Created dataset '{DATASET_NAME}' with {len(examples)} examples")
    return dataset


if __name__ == "__main__":
    create_dataset()
