"""Security configuration tests for the Flask application."""

import importlib
import os
from contextlib import contextmanager

import pytest
from flask import Flask


@contextmanager
def temporary_environment(values: dict[str, str | None]):
    previous = {name: os.environ.get(name) for name in values}
    try:
        for name, value in values.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def web_module():
    return importlib.import_module("kaicad.ui.web.app")


def configure_fresh_app(flask_environment: str, secret_key: str | None):
    module = web_module()
    test_app = Flask(__name__)
    previous_flag = module._app_configured
    module._app_configured = False
    try:
        with temporary_environment(
            {
                "FLASK_ENV": flask_environment,
                "FLASK_SECRET_KEY": secret_key,
            }
        ):
            module._configure_security(test_app)
    finally:
        module._app_configured = previous_flag

    return test_app


def test_production_requires_explicit_secret_key():
    module = web_module()
    test_app = Flask(__name__)
    previous_flag = module._app_configured
    module._app_configured = False
    try:
        with temporary_environment(
            {
                "FLASK_ENV": "production",
                "FLASK_SECRET_KEY": None,
            }
        ):
            with pytest.raises(RuntimeError, match="FLASK_SECRET_KEY"):
                module._configure_security(test_app)
    finally:
        module._app_configured = previous_flag


def test_development_generates_temporary_secret_key():
    test_app = configure_fresh_app("development", None)

    assert test_app.secret_key
    assert test_app.secret_key.startswith("dev-secret-")


def test_development_disables_csrf_for_local_iteration():
    test_app = configure_fresh_app("development", None)

    assert test_app.config["WTF_CSRF_ENABLED"] is False


def test_production_keeps_csrf_enabled():
    test_app = configure_fresh_app("production", "production-test-secret")

    assert test_app.secret_key == "production-test-secret"
    assert test_app.config.get("WTF_CSRF_ENABLED", True) is True
    assert test_app.config["WTF_CSRF_HEADERS"] == ["X-CSRFToken"]
