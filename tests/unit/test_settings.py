"""Tests for settings loading, persistence, and platform paths."""

import json
import os
import tempfile
from pathlib import Path, PurePosixPath, PureWindowsPath
from unittest.mock import patch

import pytest

from kaicad.config.settings import (
    KEYRING_AVAILABLE,
    KEYRING_SERVICE,
    KEYRING_USERNAME,
    Settings,
    get_config_dir,
)


def test_get_config_dir_windows():
    with patch("sys.platform", "win32"):
        with patch.dict(os.environ, {"APPDATA": r"C:\Users\Test\AppData\Roaming"}):
            config_dir = get_config_dir()

    assert PureWindowsPath(str(config_dir)) == PureWindowsPath(
        r"C:\Users\Test\AppData\Roaming\kAIcad"
    )


def test_get_config_dir_macos():
    with patch("sys.platform", "darwin"):
        with patch("pathlib.Path.home", return_value=Path("/Users/test")):
            config_dir = get_config_dir()

    assert PurePosixPath(config_dir) == PurePosixPath(
        "/Users/test/Library/Application Support/kAIcad"
    )


def test_get_config_dir_linux():
    with patch("sys.platform", "linux"):
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "/home/test/.config"}, clear=False):
            config_dir = get_config_dir()

    assert PurePosixPath(config_dir) == PurePosixPath("/home/test/.config/kAIcad")


def test_get_config_dir_linux_no_xdg():
    environment = os.environ.copy()
    environment.pop("XDG_CONFIG_HOME", None)

    with patch("sys.platform", "linux"):
        with patch.dict(os.environ, environment, clear=True):
            with patch("pathlib.Path.home", return_value=Path("/home/test")):
                config_dir = get_config_dir()

    assert PurePosixPath(config_dir) == PurePosixPath("/home/test/.config/kAIcad")


def test_settings_defaults():
    settings = Settings()

    assert settings.openai_model == "gpt-4o-mini"
    assert settings.openai_temperature == 0.0
    assert settings.openai_api_key == ""
    assert settings.default_project == str(Path.cwd())
    assert settings.dock_right is True


def test_settings_load_from_env():
    with patch.dict(
        os.environ,
        {
            "OPENAI_API_KEY": "sk-test-env-key",
            "OPENAI_MODEL": "gpt-4o",
            "OPENAI_TEMPERATURE": "0.7",
        },
        clear=False,
    ):
        with patch("kaicad.config.settings.CONFIG_PATH") as config_path:
            config_path.exists.return_value = False
            with patch("kaicad.config.settings.keyring") as keyring:
                keyring.get_password.return_value = None
                settings = Settings.load()

    assert settings.openai_api_key == "sk-test-env-key"
    assert settings.openai_model == "gpt-4o"
    assert settings.openai_temperature == 0.7


def test_settings_load_from_config_file():
    config_data = {
        "openai_model": "gpt-4o-mini",
        "openai_temperature": 0.5,
        "openai_api_key": "sk-test-file-key",
        "default_project": "/path/to/project",
        "dock_right": False,
    }

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"
        config_path.write_text(json.dumps(config_data), encoding="utf-8")

        with patch.dict(os.environ, {}, clear=True):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.KEYRING_AVAILABLE", False):
                    settings = Settings.load()

    assert settings.openai_model == "gpt-4o-mini"
    assert settings.openai_temperature == 0.5
    assert settings.openai_api_key == "sk-test-file-key"
    assert settings.default_project == "/path/to/project"
    assert settings.dock_right is False


def test_settings_load_env_overrides_config():
    config_data = {
        "openai_model": "gpt-4o-mini",
        "openai_temperature": 0.3,
        "openai_api_key": "",
    }

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"
        config_path.write_text(json.dumps(config_data), encoding="utf-8")

        with patch.dict(
            os.environ,
            {
                "OPENAI_MODEL": "gpt-4o",
                "OPENAI_TEMPERATURE": "0.7",
                "OPENAI_API_KEY": "sk-env-key",
            },
            clear=True,
        ):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.KEYRING_AVAILABLE", False):
                    settings = Settings.load()

    assert settings.openai_model == "gpt-4o"
    assert settings.openai_temperature == 0.7
    assert settings.openai_api_key == "sk-env-key"


def test_settings_load_with_keyring():
    if not KEYRING_AVAILABLE:
        pytest.skip("keyring not available")

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"
        config_path.write_text(
            json.dumps({"openai_model": "gpt-4o", "openai_api_key": ""}),
            encoding="utf-8",
        )

        with patch.dict(os.environ, {}, clear=True):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.keyring") as keyring:
                    keyring.get_password.return_value = "sk-keyring-key"
                    settings = Settings.load()

    assert settings.openai_api_key == "sk-keyring-key"
    keyring.get_password.assert_called_once_with(KEYRING_SERVICE, KEYRING_USERNAME)


def test_settings_save():
    settings = Settings(
        openai_model="gpt-4o",
        openai_temperature=0.8,
        openai_api_key="sk-test-key",
        default_project="/test/project",
        dock_right=False,
    )

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_dir = Path(temporary_directory) / "config"
        config_path = config_dir / "config.json"

        with patch("kaicad.config.settings.CONFIG_DIR", config_dir):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.KEYRING_AVAILABLE", False):
                    settings.save()

        saved_data = json.loads(config_path.read_text(encoding="utf-8"))

    assert saved_data["openai_model"] == "gpt-4o"
    assert saved_data["openai_temperature"] == 0.8
    assert saved_data["default_project"] == "/test/project"
    assert saved_data["dock_right"] is False


def test_settings_save_with_keyring():
    if not KEYRING_AVAILABLE:
        pytest.skip("keyring not available")

    settings = Settings(openai_api_key="sk-secret-key")

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"

        with patch("kaicad.config.settings.CONFIG_DIR", Path(temporary_directory)):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.keyring") as keyring:
                    settings.save()

        saved_data = json.loads(config_path.read_text(encoding="utf-8"))

    keyring.set_password.assert_called_once_with(
        KEYRING_SERVICE,
        KEYRING_USERNAME,
        "sk-secret-key",
    )
    assert saved_data["openai_api_key"] == ""


def test_settings_apply_env():
    settings = Settings(
        openai_model="gpt-4o",
        openai_temperature=0.9,
        openai_api_key="sk-apply-test",
    )

    with patch.dict(os.environ, {}, clear=True):
        settings.apply_env()

        assert os.environ["OPENAI_MODEL"] == "gpt-4o"
        assert os.environ["OPENAI_TEMPERATURE"] == "0.9"
        assert os.environ["OPENAI_API_KEY"] == "sk-apply-test"


def test_settings_load_invalid_config_file():
    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"
        config_path.write_text("{ invalid json }", encoding="utf-8")

        with patch.dict(os.environ, {}, clear=True):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.KEYRING_AVAILABLE", False):
                    settings = Settings.load()

    assert settings.openai_model == "gpt-4o-mini"


def test_settings_save_keyring_error_still_writes_config():
    if not KEYRING_AVAILABLE:
        pytest.skip("keyring not available")

    settings = Settings(openai_api_key="sk-test")

    with tempfile.TemporaryDirectory() as temporary_directory:
        config_path = Path(temporary_directory) / "config.json"

        with patch("kaicad.config.settings.CONFIG_DIR", Path(temporary_directory)):
            with patch("kaicad.config.settings.CONFIG_PATH", config_path):
                with patch("kaicad.config.settings.keyring") as keyring:
                    keyring.set_password.side_effect = RuntimeError("keyring unavailable")
                    settings.save()

        assert config_path.exists()


def test_settings_apply_env_ignores_empty_model_and_key():
    settings = Settings(openai_model="", openai_api_key="")

    with patch.dict(os.environ, {}, clear=True):
        settings.apply_env()

        assert "OPENAI_MODEL" not in os.environ
        assert "OPENAI_API_KEY" not in os.environ
        assert os.environ["OPENAI_TEMPERATURE"] == "0.0"
