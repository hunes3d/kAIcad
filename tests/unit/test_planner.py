"""Tests for planner fail-closed behavior."""

import json
import os
from unittest.mock import patch

from kaicad.core.planner import _demo_plan, plan_from_prompt
from kaicad.schema.plan import PLAN_SCHEMA_VERSION, Plan


def test_demo_plan_structure():
    plan = _demo_plan()
    assert isinstance(plan, Plan)
    assert plan.plan_version == PLAN_SCHEMA_VERSION
    assert len(plan.ops) == 4
    assert plan.ops[0].op == "add_component"
    assert plan.ops[0].ref == "R1"
    assert plan.ops[1].ref == "D1"
    assert plan.ops[2].op == "wire"
    assert plan.ops[3].op == "label"


def test_plan_from_prompt_no_api_key_fails_closed():
    with patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=False):
        result = plan_from_prompt("Add LED and resistor")

    assert result.plan.ops == []
    assert result.has_errors()
    assert any("OPENAI_API_KEY" in d.message for d in result.diagnostics)


def test_plan_from_prompt_invalid_model_fails_closed():
    with patch.dict(
        os.environ,
        {"OPENAI_API_KEY": "sk-test-key", "OPENAI_MODEL": "invalid-model-name"},
        clear=False,
    ):
        result = plan_from_prompt("Add component")

    assert result.plan.ops == []
    assert result.has_errors()
    assert any("model" in d.message.lower() or "supported" in d.message.lower() for d in result.diagnostics)


def test_plan_from_prompt_with_deprecated_kai_model_reports_warning():
    with patch.dict(
        os.environ,
        {"OPENAI_API_KEY": "sk-test-key", "KAI_MODEL": "gpt-4o"},
        clear=False,
    ):
        os.environ.pop("OPENAI_MODEL", None)
        result = plan_from_prompt("Test prompt")

    assert any("deprecated" in d.message.lower() for d in result.diagnostics)


def test_plan_serialization():
    plan = _demo_plan()
    json_str = plan.model_dump_json()
    assert isinstance(json_str, str)
    reloaded = Plan.model_validate(json.loads(json_str))
    assert reloaded.plan_version == plan.plan_version
    assert len(reloaded.ops) == len(plan.ops)
