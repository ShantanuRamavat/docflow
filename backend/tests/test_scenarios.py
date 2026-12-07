import json
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parents[2] / "evals"


def test_scenario_labels_match_rules():
    sys.path.insert(0, str(EVALS))
    from harness import SCENARIOS, validate_labels

    scenarios = json.loads(SCENARIOS.read_text())
    assert len(scenarios) >= 60
    assert validate_labels(scenarios) == []
