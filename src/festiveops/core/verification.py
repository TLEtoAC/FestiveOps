"""Core | Count adjacent qualifying objective samples independently of the provider."""

from .contracts import Objective, Observation


def streak(obj: Objective, previous: Observation, sample: Observation, count: int) -> int:
    """Return the new streak for one full, adjacent virtual interval, resetting on gaps."""
    if (sample.unit != obj.unit or sample.value >= obj.below or sample.id == previous.id
            or sample.at - previous.at != obj.window_seconds):
        return 0
    return count + 1
