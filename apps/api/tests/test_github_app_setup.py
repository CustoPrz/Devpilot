from pathlib import Path

from devpilot.devtools.github_app_setup import ENV_KEYS, env_values, manifest, update_env


def test_manifest_asks_for_least_privilege_and_no_webhook() -> None:
    m = manifest("devpilot-dev-x")
    # Write only where an approved action needs it: posting a review (ADR-0011).
    assert m["default_permissions"] == {
        "contents": "read",
        "pull_requests": "write",
        "metadata": "read",
    }
    assert "hook_attributes" not in m
    assert m["public"] is False
    assert m["callback_urls"] == ["http://127.0.0.1:5173/api/auth/github/callback"]


def test_update_env_replaces_active_keys_and_keeps_the_rest() -> None:
    before = (
        "DEVPILOT_DATABASE_URL=postgresql+asyncpg://x\n"
        "# DEVPILOT_GITHUB_APP_ID=\n"
        "DEVPILOT_GITHUB_APP_ID=old\n"
        "DEVPILOT_OLLAMA_MODEL=qwen3:8b\n"
    )
    after = update_env(before, {"DEVPILOT_GITHUB_APP_ID": "42"})
    lines = after.splitlines()
    assert "DEVPILOT_DATABASE_URL=postgresql+asyncpg://x" in lines
    assert "# DEVPILOT_GITHUB_APP_ID=" in lines
    assert "DEVPILOT_OLLAMA_MODEL=qwen3:8b" in lines
    assert [line for line in lines if line.startswith("DEVPILOT_GITHUB_APP_ID=")] == [
        "DEVPILOT_GITHUB_APP_ID=42"
    ]
    # Running it again does not duplicate the block.
    assert (
        update_env(after, {"DEVPILOT_GITHUB_APP_ID": "42"}).count("DEVPILOT_GITHUB_APP_ID=42") == 1
    )


def test_env_values_map_the_conversion_response() -> None:
    app = {"id": 1, "slug": "s", "client_id": "c", "client_secret": "x", "webhook_secret": None}
    values = env_values(app, Path("../../.local/github-app.pem"))
    assert set(values) <= set(ENV_KEYS)
    assert "DEVPILOT_GITHUB_WEBHOOK_SECRET" not in values
    assert values["DEVPILOT_GITHUB_PRIVATE_KEY_PATH"] == "../../.local/github-app.pem"
