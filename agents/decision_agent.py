import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Union

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.append(str(PROJECT_ROOT))


def make_decision(
    json_or_dict: Union[str, Dict[str, Any]] = "data/output/validated_invoice.json",
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate a final human-readable audit decision report based on validation results.
    """
    if isinstance(json_or_dict, dict):
        data = json_or_dict
    else:
        json_path = str(json_or_dict)
        if not os.path.exists(json_path):
            return {
                "decision": "NEEDS_REVISION",
                "message": f"Validation data not found at {json_path}",
                "summary": "Audit could not complete because validation output is missing.",
                "field_issues": [],
                "errors": ["Validation result file missing"],
            }

        try:
            with open(json_path, "r", encoding="utf-8") as file:
                data = json.load(file)
        except Exception as exc:
            return {
                "decision": "NEEDS_REVISION",
                "message": f"Error reading validation JSON: {exc}",
                "summary": "Audit failed because validation output could not be read.",
                "field_issues": [],
                "errors": [str(exc)],
            }

    if not isinstance(data, dict):
        data = {}

    field_issues = data.get("field_issues") if isinstance(data.get("field_issues"), list) else []
    errors = data.get("errors") if isinstance(data.get("errors"), list) else []
    status = data.get("status", "Invalid")

    missing_count = sum(1 for i in field_issues if isinstance(i, dict) and i.get("status") == "Blank")
    wrong_count = len(field_issues) - missing_count

    if status == "Valid" and len(field_issues) == 0:
        decision = {
            "decision": "PASSED",
            "message": "Invoice passed all field validation checks without errors.",
            "summary": "Ready for approval — all mandatory fields are present and financial totals reconcile.",
            "field_issues": [],
            "errors": [],
        }
    else:
        decision = {
            "decision": "NEEDS_REVISION",
            "message": f"Validation identified {len(field_issues)} field issue(s) that require attention.",
            "summary": (
                f"Revision required — {missing_count} missing field(s) and "
                f"{wrong_count} data/calculation error(s) found. Review suggestions to fix."
            ),
            "field_issues": field_issues,
            "errors": errors,
        }

    write_path = output_path if output_path else "data/output/final_decision.json"
    parent_dir = os.path.dirname(write_path)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    with open(write_path, "w", encoding="utf-8") as file:
        json.dump(decision, file, indent=4)

    return decision


if __name__ == "__main__":
    result = make_decision()
    print(json.dumps(result, indent=4))
