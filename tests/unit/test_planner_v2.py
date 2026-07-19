"""Behavioral tests for the settings-backed schematic planner."""

import builtins
import json
from unittest.mock import MagicMock, patch

import pytest

from kaicad.config.settings import Settings
from kaicad.core.planner_v2 import (
    KICAD_GRID_MM,
    _demo_plan,
    _snap_to_grid,
    plan_from_prompt,
)
from kaicad.schema.plan import Plan


def planner_settings(
    api_key: str = "sk-test-key", model: str = "gpt-4o-mini"
) -> Settings:
    return Settings(
        openai_model=model,
        openai_temperature=0.0,
        openai_api_key=api_key,
        default_project="",
        dock_right=True,
    )


def resistor_plan_json() -> str:
    return json.dumps(
        {
            "plan_version": 1,
            "ops": [
                {
                    "op": "add_component",
                    "ref": "R1",
                    "symbol": "Device:R",
                    "value": "1k",
                    "at": [80, 50],
                    "rot": 0,
                }
            ],
        }
    )


def assert_planning_blocked(result, expected_message: str) -> None:
    assert result.plan.ops == []
    assert any(
        diagnostic.severity == "error" and expected_message in diagnostic.message
        for diagnostic in result.diagnostics
    )


def test_grid_snapping_preserves_aligned_coordinates():
    assert _snap_to_grid(1.27, 2.54) == (1.27, 2.54)


def test_grid_snapping_rounds_to_nearest_grid_point():
    x, y = _snap_to_grid(1.0, 2.0, grid=KICAD_GRID_MM)
    assert x == pytest.approx(1.27)
    assert y == pytest.approx(2.54)


def test_grid_snapping_rejects_nonpositive_spacing():
    with pytest.raises(ValueError, match="Grid spacing must be positive"):
        _snap_to_grid(1.0, 2.0, grid=0)


def test_demo_plan_is_available_only_as_explicit_demo_data():
    plan = _demo_plan()

    assert isinstance(plan, Plan)
    assert {operation.ref for operation in plan.ops if hasattr(operation, "ref")} == {
        "R1",
        "D1",
    }


def test_missing_api_key_produces_no_schematic_operations():
    result = plan_from_prompt("Add an LED", settings=planner_settings(api_key=""))

    assert_planning_blocked(result, "credentials are not configured")


def test_settings_load_failure_produces_no_schematic_operations():
    with patch(
        "kaicad.core.planner_v2.Settings.load",
        side_effect=OSError("config unavailable"),
    ):
        result = plan_from_prompt("Add an LED")

    assert_planning_blocked(result, "settings could not be loaded")


def test_unsupported_model_produces_no_schematic_operations():
    result = plan_from_prompt(
        "Add an LED",
        settings=planner_settings(model="gpt-999-nonexistent"),
    )

    assert_planning_blocked(result, "is not supported")


def test_responses_api_returns_validated_plan():
    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.return_value.output_text = resistor_plan_json()

        result = plan_from_prompt("Add a resistor", settings=planner_settings())

    assert len(result.plan.ops) == 1
    assert result.plan.ops[0].ref == "R1"
    assert "Responses API" in result.diagnostics[0].message


def test_chat_completions_is_used_when_responses_api_fails():
    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.side_effect = RuntimeError("endpoint unavailable")
        client.chat.completions.create.return_value.choices[
            0
        ].message.content = resistor_plan_json()

        result = plan_from_prompt("Add a resistor", settings=planner_settings())

    assert len(result.plan.ops) == 1
    assert "Chat Completions" in result.diagnostics[0].message


def test_invalid_json_produces_no_schematic_operations():
    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.side_effect = RuntimeError("endpoint unavailable")
        client.chat.completions.create.return_value.choices[
            0
        ].message.content = "not json"

        result = plan_from_prompt("Add a resistor", settings=planner_settings())

    assert_planning_blocked(result, "not valid JSON")


def test_api_failure_produces_no_schematic_operations():
    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.side_effect = RuntimeError("responses failed")
        client.chat.completions.create.side_effect = RuntimeError("rate limited")

        result = plan_from_prompt("Add a resistor", settings=planner_settings())

    assert_planning_blocked(result, "Schematic planning failed")


def test_missing_openai_dependency_produces_no_schematic_operations():
    real_import = builtins.__import__

    def import_without_openai(name, *args, **kwargs):
        if name == "openai":
            raise ImportError("openai is unavailable")
        return real_import(name, *args, **kwargs)

    with patch("builtins.__import__", side_effect=import_without_openai):
        result = plan_from_prompt("Add a resistor", settings=planner_settings())

    assert_planning_blocked(result, "package is not installed")


def test_model_override_is_sent_to_the_api():
    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.return_value.output_text = resistor_plan_json()

        plan_from_prompt(
            "Add a resistor",
            settings=planner_settings(),
            model_override="gpt-4o",
        )

    assert client.responses.create.call_args.kwargs["model"] == "gpt-4o"


def test_temperature_is_sent_to_chat_completions():
    settings = planner_settings()
    settings.openai_temperature = 0.7

    with patch("openai.OpenAI") as openai_client:
        client = MagicMock()
        openai_client.return_value = client
        client.responses.create.side_effect = RuntimeError("endpoint unavailable")
        client.chat.completions.create.return_value.choices[
            0
        ].message.content = resistor_plan_json()

        plan_from_prompt("Add a resistor", settings=settings)

    assert client.chat.completions.create.call_args.kwargs["temperature"] == 0.7
