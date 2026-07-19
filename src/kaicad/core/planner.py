import json
import logging
import os

from kaicad.core.models import get_default_model, get_real_model_name, validate_model_for_json
from kaicad.schema.plan import PLAN_SCHEMA_VERSION, Diagnostic, Plan, PlanResult

logger = logging.getLogger(__name__)


def _demo_plan() -> Plan:
    """Return the explicit demo plan used by demos and tests only."""
    demo = {
        "plan_version": PLAN_SCHEMA_VERSION,
        "ops": [
            {"op": "add_component", "ref": "R