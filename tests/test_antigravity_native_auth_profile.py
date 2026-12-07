"""Explicit file-backed OAuth profiles for native Antigravity sessions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import omnigent.antigravity_native_bridge as bridge

AUTH_DIR_ENV = "OMNIGENT_ANTIGRAVITY_AUTH_DIR"
TOKEN_PATH = Path("antigravity-cli/antigravity-oauth-token")


@pytest.fixture
def real_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "real-home"
    token = home / ".gemini" / TOKEN_PATH
    token.parent.mkdir(parents=True)
    token.write_text("original-account", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    monkeypatch.delenv(AUTH_DIR_ENV, raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    return home


def make_profile(tmp_path: Path) -> Path:
    profile = tmp_path / "second-account" / ".gemini"
    token = profile / TOKEN_PATH
    token.parent.mkdir(parents=True)
    token.write_text("selected-account", encoding="utf-8")
    return profile


def test_unselected_auth_profile_keeps_default_login(real_home: Path, tmp_path: Path) -> None:
    session = tmp_path / "session"
    assert bridge.seed_isolated_agy_home(session) == {}
    copied = bridge.agy_gemini_dir(session) / TOKEN_PATH
    assert copied.read_text(encoding="utf-8") == "original-account"


def test_selected_auth_profile_keeps_real_home_and_plugins(
    real_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = make_profile(tmp_path)
    (profile / "google_accounts.json").write_text('{"active": "selected"}', encoding="utf-8")
    plugins = real_home / ".gemini" / "config" / "plugins"
    plugins.mkdir(parents=True)
    (plugins / "personal-plugin").write_text("plugin", encoding="utf-8")
    monkeypatch.setenv(AUTH_DIR_ENV, str(profile))
    session = tmp_path / "session"

    for _ in range(2):
        assert bridge.seed_isolated_agy_home(session) == {}

    isolated = bridge.agy_gemini_dir(session)
    assert (isolated / TOKEN_PATH).read_text(encoding="utf-8") == "selected-account"
    assert (isolated / TOKEN_PATH).stat().st_mode & 0o777 == 0o600
    assert (isolated / "google_accounts.json").read_text(
        encoding="utf-8"
    ) == '{"active": "selected"}'
    assert (isolated / "config" / "plugins").resolve() == plugins
    assert (profile / TOKEN_PATH).read_text(encoding="utf-8") == "selected-account"
    assert (real_home / ".gemini" / TOKEN_PATH).read_text(encoding="utf-8") == "original-account"
    assert Path.home() == real_home


@pytest.mark.parametrize("problem", ["missing-directory", "missing-token", "empty-token"])
def test_invalid_selected_auth_profile_never_falls_back(
    real_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    profile = make_profile(tmp_path)
    if problem == "missing-directory":
        profile = tmp_path / "missing-profile"
    elif problem == "missing-token":
        (profile / TOKEN_PATH).unlink()
    else:
        (profile / TOKEN_PATH).write_text("", encoding="utf-8")
    monkeypatch.setenv(AUTH_DIR_ENV, str(profile))
    session = tmp_path / "session"
    stale = bridge.agy_gemini_dir(session) / TOKEN_PATH
    stale.parent.mkdir(parents=True)
    stale.write_text("existing-session-account", encoding="utf-8")

    with pytest.raises(RuntimeError, match=AUTH_DIR_ENV):
        bridge.seed_isolated_agy_home(session)

    assert stale.read_text(encoding="utf-8") == "existing-session-account"


def test_unreadable_selected_auth_profile_has_clear_error(
    real_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = make_profile(tmp_path)
    monkeypatch.setenv(AUTH_DIR_ENV, str(profile))
    read_bytes = Path.read_bytes

    def read_selected(path: Path) -> bytes:
        if path == profile / TOKEN_PATH:
            raise PermissionError("not readable")
        return read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", read_selected)
    with pytest.raises(RuntimeError, match=AUTH_DIR_ENV):
        bridge.seed_isolated_agy_home(tmp_path / "session")


def test_selected_auth_profile_removes_stale_optional_account_markers(
    real_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = make_profile(tmp_path)
    session = tmp_path / "session"
    isolated = bridge.agy_gemini_dir(session)
    isolated.mkdir(parents=True)
    (isolated / "oauth_creds.json").write_text("old-token", encoding="utf-8")
    (isolated / "google_accounts.json").write_text("old-identity", encoding="utf-8")
    monkeypatch.setenv(AUTH_DIR_ENV, str(profile))

    bridge.seed_isolated_agy_home(session)

    assert not (isolated / "oauth_creds.json").exists()
    assert not (isolated / "google_accounts.json").exists()
    assert (isolated / TOKEN_PATH).read_text(encoding="utf-8") == "selected-account"


def test_selected_oauth_profile_wins_over_ambient_api_key(
    real_home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "other-harness-key")
    session_home = tmp_path / "session-home"
    bridge.ensure_agy_feedback_survey_disabled(session_home)
    settings = session_home / ".gemini" / "antigravity-cli" / "settings.json"
    assert json.loads(settings.read_text(encoding="utf-8"))["modelProvider"] == "gemini"
    assert bridge.agy_oauth_env_unset() == []

    monkeypatch.setenv(AUTH_DIR_ENV, str(make_profile(tmp_path)))
    bridge.ensure_agy_feedback_survey_disabled(session_home)

    assert "modelProvider" not in json.loads(settings.read_text(encoding="utf-8"))
    assert "GEMINI_API_KEY" in bridge.agy_oauth_env_unset()
    assert bridge.os.environ["GEMINI_API_KEY"] == "other-harness-key"
