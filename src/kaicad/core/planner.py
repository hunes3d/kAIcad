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
            {"op": "add_component", "ref": "R1", "symbol": "Device:R", "value": "1k", "at": [80, 50], "rot": 0},
            {"op": "add_component", "ref": "D1", "symbol": "Device:LED", "value": "RED", "at": [120, 50], "rot": 0},
            {"op": "wire", "from": "R1:2", "to": "D1:A"},
            {"op": "label", "net": "LED_K", "at": [120, 46]},
        ],
    }
    return Plan.model_validate(demo)


def _blocked_plan() -> Plan:
    """Return a valid no-op plan when planning cannot be completed safely."""
    return Plan(plan_version=PLAN_SCHEMA_VERSION, ops=[])


def plan_from_prompt(prompt: str) -> PlanResult:
    """Generate a validated plan from a natural-language prompt.

    Planning fails closed. Missing credentials, unsupported models, malformed model
    output, and API failures return an empty plan with an error diagnostic. A demo
    circuit is never substituted for a user's request.
    """
    diagnostics = []

    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        diagnostics.append(
            Diagnostic(
                stage="planner",
                severity="error",
                message="OPENAI_API_KEY is not configured; no plan was generated",
                suggestion="Set OPENAI_API_KEY and retry. Use an explicit demo command for demo data.",
            )
        )
        return PlanResult(plan=_blocked_plan(), diagnostics=diagnostics)

    model = os.getenv("OPENAI_MODEL") or os.getenv("KAI_MODEL", get_default_model())

    if os.getenv("KAI_MODEL") and not os.getenv("OPENAI_MODEL"):
        diagnostics.append(
            Diagnostic(
                stage="planner",
                severity="warning",
                message="KAI_MODEL is deprecated, use OPENAI_MODEL instead",
                suggestion="Set OPENAI_MODEL environment variable",
            )
        )

    is_valid, error_msg = validate_model_for_json(model)
    if not is_valid:
        diagnostics.append(
            Diagnostic(
                stage="planner",
                severity="error",
                message=error_msg,
                suggestion=f"Use a supported model like {get_default_model()}",
            )
        )
        return PlanResult(plan=_blocked_plan(), diagnostics=diagnostics)

    real_model = get_real_model_name(model)
    logger.info("Using model: %s", real_model)
    schema = Plan.model_json_schema()
    response_error = None

    try:
        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=api_key)
        try:
            resp = client.responses.create(
                model=real_model,
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You are a KiCad schematic planning assistant. "
                            "Given a user request for schematic edits, output only a JSON object "
                            "that matches the supplied schema. Do not include explanations."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "kAIcadPlan", "schema": schema, "strict": True},
                },
            )
            content = getattr(resp, "output_text", None)
            if not content and getattr(resp, "output", None):
                parts = getattr(resp.output[0], "content", None)
                if parts:
                    content = getattr(parts[0], "text", None)
            if not content:
                raise RuntimeError("Empty response content from Responses API")
            plan = Plan.model_validate(json.loads(content))
            diagnostics.append(
                Diagnostic(
                    stage="planner",
                    severity="info",
                    message=f"Generated plan with {len(plan.ops)} operations using {real_model}",
                )
            )
            return PlanResult(plan=plan, diagnostics=diagnostics)
        except Exception as exc:
            response_error = exc
            logger.info("Responses API planning failed; trying Chat Completions", exc_info=True)
    except Exception as exc:
        response_error = exc
        logger.info("OpenAI client initialization failed", exc_info=True)

    try:
        from openai import OpenAI  # type: ignore

        client = OpenAI(api_key=api_key)
        completion_params = {
            "model": real_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are a KiCad schematic planning assistant. Return only a JSON object "
                        "conforming to this schema:\n" + json.dumps(schema)
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        temperature = os.getenv("OPENAI_TEMPERATURE")
        if temperature is not None:
            try:
                completion_params["temperature"] = float(temperature)
            except ValueError:
                diagnostics.append(
                    Diagnostic(
                        stage="planner",
                        severity="warning",
                        message="OPENAI_TEMPERATURE is invalid and was ignored",
                    )
                )

        completion = client.chat.completions.create(**completion_params)
        content = completion.choices[0].message.content
        if not content:
            raise RuntimeError("Empty response content from Chat Completions API")
        plan = Plan.model_validate(json.loads(content))
        diagnostics.append(
            Diagnostic(
                stage="planner",
                severity="info",
                message=f"Generated plan with {len(plan.ops)} operations using {real_model} (chat mode)",
            )
        )
        return PlanResult(plan=plan, diagnostics=diagnostics)
    except Exception as exc:
        logger.error("OpenAI planning failed", exc_info=True)
        detail = str(exc)
        if response_error is not None:
            detail = f"Responses API: {response_error}; Chat Completions: {exc}"
        diagnostics.append(
            Diagnostic(
                stage="planner",
                severity="error",
                message=f"OpenAI planning failed; no plan was generated: {detail}",
                suggestion="Check credentials, model availability, network access, and API compatibility, then retry.",
            )
        )
        return PlanResult(plan=_blocked_plan(), diagnostics=diagnostics)
