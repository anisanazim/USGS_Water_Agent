import json

from run_eval import ROOT, current_resolver, evaluate


def test_golden():
    result = evaluate(current_resolver)
    print("\nCategory | Accuracy")
    for category, accuracy in result["per_category"].items():
        print(f"{category} | {accuracy:.2%}")
    print(f"Overall | {result['accuracy']:.2%}")
    threshold = json.loads((ROOT / "threshold.json").read_text())
    assert result["accuracy"] >= threshold["accuracy"], result["failures"]
