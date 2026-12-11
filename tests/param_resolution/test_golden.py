import json

from run_eval import ROOT, station_resolver, evaluate


def test_golden():
    result = evaluate(station_resolver)
    print("\nCategory | Accuracy")
    for category, accuracy in result["per_category"].items():
        print(f"{category} | {accuracy:.2%}")
    print(f"Overall | {result['accuracy']:.2%}")
    threshold = json.loads((ROOT / "threshold.json").read_text())
    assert result["accuracy"] >= threshold["accuracy"], result["failures"]
    assert result["per_category"]["station"] == 1
