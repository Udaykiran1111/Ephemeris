"""
The one source for result wording shared by every Plan path (V1 JSON, OEM, V2 screen and sweep, saved rows,
exports and the frontend via GET /plan/wording). Do not copy these strings elsewhere; import them.
"""
from __future__ import annotations

# docs/internal/step14_spacetrack_plan.md section 4, unchanged.
CONJUNCTION_ASSESSMENT_WARNING = (
    "Not for conjunction assessment. Ephemeris screens against public general-perturbations element sets "
    "(TLE/OMM). Their accuracy is not sufficient for conjunction assessment or collision-avoidance decisions. "
    "Spacecraft operators should contact the 18th Space Defense Squadron (18 SDS) through Space-Track.org for "
    "conjunction assessment. Not for safety-of-life use."
)
SYNTHETIC_BANNER = "SYNTHETIC TRAJECTORY — not a real vehicle"


def honesty_fields(synthetic: bool | None) -> dict:
    """The fields every screening result, saved row and export carries."""
    return {"warning": CONJUNCTION_ASSESSMENT_WARNING, "synthetic": bool(synthetic),
            "synthetic_banner": SYNTHETIC_BANNER if synthetic else None}
