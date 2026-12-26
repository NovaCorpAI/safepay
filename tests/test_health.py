"""GET /api/health asks the model provider whether the configured models
still exist. A provider retiring a model (Nebius did, Dec 2026) must turn the
watch red instead of silently holding every payment."""

from __future__ import annotations

import os

import pytest

for _k in ("NEBIUS_API_KEY", "TAVILY_API_KEY", "PAYPAL_CLIENT_ID", "PAYPAL_SECRET", "SUPABASE_URL",
           "SUPABASE_SERVICE_ROLE_KEY", "SAFEPAY_OPERATOR_TOKEN"):
    os.environ[_k] = ""

import webapp.app as appmod  # noqa: E402
from webapp.app import app, _reset_agent  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    _reset_agent()
    monkeypatch.setattr(appmod, "_RL_MAX", 0)
    monkeypatch.setattr(appmod, "_HEALTH_CACHE", {})
    return app.test_client()


def test_without_a_model_key_the_check_is_skipped_and_healthy(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.get_json()
    assert body["ok"] is True and body["model"]["status"] == "skipped"


def test_a_retired_model_turns_health_red(client, monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")
    monkeypatch.setattr(appmod, "_model_ids", lambda: {"nvidia/some-other-model"})
    r = client.get("/api/health")
    assert r.status_code == 503
    body = r.get_json()
    assert body["ok"] is False and body["model"]["status"] == "missing"
    assert body["model"]["configured"]


def test_models_present_is_healthy_and_cached(client, monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")
    calls = []

    def ids():
        calls.append(1)
        return {appmod._reasoning_model(), appmod._studio_model()}

    monkeypatch.setattr(appmod, "_model_ids", ids)
    assert client.get("/api/health").get_json()["ok"] is True
    assert client.get("/api/health").status_code == 200
    assert len(calls) == 1          # the provider is asked once per cache window


def test_provider_unreachable_is_reported_not_raised(client, monkeypatch):
    monkeypatch.setenv("NEBIUS_API_KEY", "test-key")

    def boom():
        raise RuntimeError("connection refused")

    monkeypatch.setattr(appmod, "_model_ids", boom)
    r = client.get("/api/health")
    assert r.status_code == 503 and r.get_json()["model"]["status"] == "unreachable"


def test_default_models_are_ones_the_provider_serves(monkeypatch):
    monkeypatch.delenv("NEBIUS_MODEL", raising=False)
    monkeypatch.delenv("NEBIUS_STUDIO_MODEL", raising=False)
    from safepay.config import Config
    assert Config.from_env().nebius_model == "nvidia/Nemotron-3.5-Super-VL"
    assert appmod._studio_model() == "nvidia/Nemotron-3.5-Super-VL"
