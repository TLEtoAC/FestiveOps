"""Sale lab | Verify symptom grouping and fail-closed recovery from offline evidence."""

import json
from pathlib import Path

import pytest

from festiveops.adapters.sale_report import report


def _evidence():
    series = {key: {f"00:0{i}": value for i in range(4)} for key, value in dict(
        attempted=100, completed=99, failed=1, probesuccess=1, heartbeat=1,
        targetresponsetime=0.8, cpu=75).items()}
    series["cpu"]["00:00"] = 90
    return {"dateUTC": "2026-12-20", "series": series}


def test_live_replay():
    """Infer the observed faults without incident labels or alarm states."""
    evidence = json.loads(Path("docs/branches/faults-20261219.json").read_text())
    result = report({"dateUTC": evidence["dateUTC"], "series": evidence["series"]})
    assert result.count("Possible payment outage") == 2
    assert result.count("Possible slow dependency") == 2
    assert result.count("Recovery verified") == 4
    assert "Checkout saturation" not in result
    assert "795/795 completed" in result


def test_saturation_recovery():
    """Accept three adjacent minutes exactly at the inclusive cutoffs."""
    result = report(_evidence())
    assert "Checkout saturation" in result and "approval for two" in result
    assert "Recovery verified through the 00:03 minute" in result


@pytest.mark.parametrize("key,value", [
    ("heartbeat", 0), ("probesuccess", 0), ("attempted", 99), ("completed", 98),
    ("cpu", None), ("cpu", float("nan")), ("targetresponsetime", 0.801),
])
def test_bad_window(key, value):
    """Block recovery on missing, degraded or inconsistent data despite an OK alarm."""
    evidence = _evidence()
    evidence["history"] = [["00:03", "OK"]]
    evidence["series"][key]["00:02"] = value
    assert "Recovery unverified" in report(evidence)


def test_nonadjacent():
    """Do not combine separated healthy periods into a recovery streak."""
    evidence = _evidence()
    for series in evidence["series"].values():
        series["00:04"] = series.pop("00:03")
    assert "Recovery unverified" in report(evidence)


def test_rule_assessment():
    """Diagnose only from series and hold advice on missing evidence."""
    from festiveops.adapters.sale_report import assessment

    series = _evidence()["series"]
    assert assessment(series)[0] == "Checkout saturation"
    series["cpu"]["00:00"] = 35
    assert assessment(series)[0] == "No threshold breach"
    del series["cpu"]["00:01"]
    assert assessment(series)[0] == "Insufficient evidence"
