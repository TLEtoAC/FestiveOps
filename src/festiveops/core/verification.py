"""Core | Count adjacent qualifying objective samples independently of the provider."""

from .contracts import Objective, Observation


def healthy(obj: Objective, sample: Observation) -> bool:
    """Require full customer coverage for samples carrying traffic counters."""
    return sample.value < obj.below and (sample.attempted is None or (
        sample.attempted >= 100 and sample.failed is not None
        and sample.failed * 100 <= sample.attempted and sample.probe is True))


def streak(obj: Objective, previous: Observation, sample: Observation, count: int) -> int:
    """Return the new streak for one full, adjacent virtual interval, resetting on gaps."""
    if (sample.unit != obj.unit or not healthy(obj, sample) or sample.id == previous.id
            or sample.at - previous.at != obj.window_seconds):
        return 0
    return count + 1
