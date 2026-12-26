"""Scenario inputs for the Silverstone sprint. These are knobs, not team measurements."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Setup:
    label: str
    wear: float = 1.0
    warmup: float = 1.0
    service: float = 2.5
    hard_spares: int = 1
    pace: float = 0.0


PROFILES = {
    "standard": Setup("Standard"),
    "protect": Setup("Tyre saving", wear=0.86, pace=0.16),
    "attack": Setup("Push pace", wear=1.16, pace=-0.15),
    "cold": Setup("Slow warm-up", warmup=2.0),
    "slow": Setup("Slow crew", service=4.5),
    "scrubbed": Setup("No spare hard", hard_spares=0),
}
BASE_SERVICE = PROFILES["standard"].service
VSC_LOSS = 14.0
WARMUP = {"SOFT": 0.18, "MEDIUM": 0.45, "HARD": 0.95, "INTER": 0.28, "WET": 0.35}


@dataclass(frozen=True)
class Rejoin:
    behind: str | None = None  # car just ahead of our projected exit
    gap: float | None = None
    penalty: float = 0.0


def position_cost(gap):
    """Expected cost of emerging behind a close rival. Smooth inside timing uncertainty."""
    return 1.25 * min(1.0, max(0.0, 0.5 - gap / 0.6))
