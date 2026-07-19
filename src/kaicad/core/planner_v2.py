"""Schema-first planner with settings and model-registry integration."""

from __future__ import annotations

import json
import logging
from typing import Optional

from kaicad.config.settings import Settings
from kaicad.core.model_registry import ModelRegistry
from kaicad.schema.plan import PLAN_SCHEMA_VERSION, Diagnostic, Plan, PlanResult

logger = logging.getLogger(__name__)

KICAD_GRID_MM = 1.27

SYSTEM_PROMPT = """You create KiCad schematic operation plans.

Return one JSON object that conforms to the supplied schema. Do not include
Markdown or explanatory text. Coordinates use millimetres and should align to
the 1.27 mm schematic grid.
"""


def _snap_to_grid(
    x: float, y: float, grid: float = KICAD_GRID_MM
) -> tuple[float, float]:
    """Return coordinates rounded to the nearest schematic grid point."""
    if grid <= 0:
        raise ValueError(f"Grid spacing must be positive; received {grid}")
    return round(x / grid) * grid, round(y / grid) * grid


def _demo_plan() -> Plan:
    """Return the demonstration circuit used by explicit demo commands."""
    return Plan.model_validate(
        {
            "plan_version": PLAN_SCHEMA_VERSION,
            "ops": [
                {
                    "op": "add_component",
                    "ref": "R1",
                    "symbol": "Device:R",
                    "value": "220",
                    "at": [80.01, 50.8],
                    "rot": 0,
                },
                {
                    "op": "add_component",
                    "ref": "D1",
                    "symbol": "Device:LED",
                    "value": "RED",
                    "at": [101.6, 50.8],
                    "rot": 0,
                },
                {"op": "wire", "from": "R1:2", "to": "D1:1"},
                {"op": "label", "net": "VCC", "at": [76.2, 50.8]},
                {"op": "label", "net": "GND", "at": [106.68, 50.8]},
            ],
        }
    )


def _blocked_plan() -> Plan:
    """Return a valid plan that cannot modify a schematic."""
    return Plan(plan_version=PLAN_SCHEMA_VERSION, ops=[])


def _failure(message: str, suggestion: str) -> PlanResult:
    return PlanResult(
        plan=_blocked_plan(),
        diagnostics=[
            Diagnostic(
                stage="planner",
                severity="error",
                message=message,
                suggestion=suggestion,
            )
        ],
    )


def _parse_plan(content: str | None, source: str, model: str) -> PlanResult:
    if not content:
        raise RuntimeError(f"{source} returned an empty response")

    plan = Plan.model_validate(json.loads(content))
    return PlanResult(
        plan=plan,
        diagnostics=[
            Diagnostic(
                stage="planner",
                severity="info",
                message=f"Generated {len(plan.ops)} operations using {model} via {source}",
            )
        ],
    )


def plan_from_prompt(
    prompt: str,
    settings: Optional[Settings] = None,
    model_override: Optional[str] = None,
) -> PlanResult:
    """Generate a validated schematic plan and fail closed on planning errors."""
    if settings is None:
        try:
            settings = Settings.load()
        except Exception as exc:
            logger.error("Unable to load planner settings", exc_info=True)
            return _failure(
                f"Planner settings could not be loaded: {exc}",
                "Check the configuration file and credential-store access, then retry.",
            )

    if not settings.openai_api_key:
        return _failure(
            "OpenAI credentials are not configured; no plan was generated",
            "Configure an API key in settings or OPENAI_API_KEY, then retry.",
        )

    model = model_override or settings.openai_model
    registry = ModelRegistry()
    if not registry.is_valid_model(model):
        available = registry.get_available_models()
        examples = ", ".join(available[:5])
        return _failure(
            f"Model '{model}' is not supported for schematic planning",
            f"Choose a supported model such as: {examples}",
        )

    schema = Plan.model_json_schema()
    responses_error: Exception | None = None

    try:
        from openai import OpenAI
    except ImportError:
        return _failure(
            "The OpenAI Python package is not installed; no plan was generated",
            "Install the project dependencies and retry.",
        )

    client = OpenAI(api_key=settings.openai_api_key)

    try:
        response = client.responses.create(
            model=model,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "kAIcadPlan",
                    "schema": schema,
                    "strict": True,
                },
            },
        )
        return _parse_plan(
            getattr(response, "output_text", None), "Responses API", model
        )
    except Exception as exc:
        responses_error = exc
        logger.info(
            "Responses API planning failed; trying Chat Completions", exc_info=True
        )

    try:
        completion = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": f"{SYSTEM_PROMPT}\nSchema:\n{json.dumps(schema)}",
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=settings.openai_temperature,
        )
        content = completion.choices[0].message.content
        return _parse_plan(content, "Chat Completions", model)
    except json.JSONDecodeError as exc:
        logger.error("Planner returned invalid JSON", exc_info=True)
        return _failure(
            f"Planner response was not valid JSON: {exc}",
            "Retry the request or choose another supported model.",
        )
    except Exception as exc:
        logger.error("Schematic planning failed", exc_info=True)
        return _failure(
            f"Schematic planning failed; Responses API: {responses_error}; Chat Completions: {exc}",
            "Check credentials, model availability, network access, and API compatibility, then retry.",
        )
