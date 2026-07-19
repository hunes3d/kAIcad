"""Smoke tests for the core package surfaces."""

import os
from unittest.mock import patch

from kaicad.config.settings import Settings
from kaicad.schema.plan import AddComponent, Label, Plan, Wire


def test_schema_accepts_supported_operations():
    plan = Plan.model_validate(
        {
            "ops": [
                {
                    "op": "add_component",
                    "ref": "R1",
                    "symbol": "Device:R",
                    "value": "1k",
                    "at": [100, 100],
                    "rot": 0,
                },
                {"op": "label", "net": "VCC", "at": [120, 100]},
                {"op": "wire", "from": "R1:1", "to": "R2:2"},
            ]
        }
    )

    assert len(plan.ops) == 3
    assert isinstance(plan.ops[0], AddComponent)
    assert isinstance(plan.ops[1], Label)
    assert isinstance(plan.ops[2], Wire)


def test_schema_serialization_uses_wire_aliases():
    plan = Plan(ops=[Wire(op="wire", from_="R1:1", to="R2:2")])

    dumped = plan.model_dump(by_alias=True)

    assert "from" in dumped["ops"][0]
    assert "from_" not in dumped["ops"][0]


def test_settings_round_trip_uses_persisted_values(tmp_path):
    import kaicad.config.settings as settings_module

    config_dir = tmp_path / ".kAIcad"
    config_path = config_dir / "config.json"
    original_dir = settings_module.CONFIG_DIR
    original_path = settings_module.CONFIG_PATH
    saved_environment = {
        name: os.environ.get(name)
        for name in ("OPENAI_MODEL", "OPENAI_TEMPERATURE", "OPENAI_API_KEY")
    }

    try:
        settings_module.CONFIG_DIR = config_dir
        settings_module.CONFIG_PATH = config_path
        for name in saved_environment:
            os.environ.pop(name, None)

        settings = Settings(
            openai_model="gpt-4o",
            openai_temperature=0.5,
            openai_api_key="test-key",
            default_project="/test/path",
        )
        with patch("kaicad.config.settings.KEYRING_AVAILABLE", False):
            settings.save()
            loaded = Settings.load()

        assert loaded.openai_model == "gpt-4o"
        assert loaded.openai_temperature == 0.5
        assert loaded.openai_api_key == "test-key"
    finally:
        settings_module.CONFIG_DIR = original_dir
        settings_module.CONFIG_PATH = original_path
        for name, value in saved_environment.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def test_primary_modules_import():
    from kaicad.core.planner import plan_from_prompt
    from kaicad.core.writer import apply_plan
    from kaicad.ui.cli import main
    from kaicad.ui.web.app import create_app

    assert callable(main)
    assert callable(create_app)
    assert callable(plan_from_prompt)
    assert callable(apply_plan)
