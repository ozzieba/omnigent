"""Compatibility coverage for optional runner environment-profile metadata."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from omnigent.entities import Conversation
from omnigent.runner.session_init_protocol import (
    SESSION_INIT_PROTOCOL_VERSION,
    build_runner_session_init_payload,
    parse_runner_session_init_envelope,
)


@dataclass
class _ProfileConversation(Conversation):
    environment_profile: str | None = None


def test_current_conversation_without_profile_keeps_legacy_default() -> None:
    conversation = Conversation(
        id="conv_compat",
        created_at=10,
        updated_at=11,
        root_conversation_id="conv_compat",
        agent_id="agent_compat",
    )
    envelope = parse_runner_session_init_envelope(
        build_runner_session_init_payload(conversation, server_version="test")
    )
    assert envelope is not None
    assert envelope.snapshot.environment_profile is None


@pytest.mark.parametrize("profile", [None, "environment-profile-v1"])
def test_profile_record_roundtrip_preserves_optional_metadata(
    profile: str | None,
) -> None:
    conversation = _ProfileConversation(
        id="conv_compat",
        created_at=10,
        updated_at=11,
        root_conversation_id="conv_compat",
        agent_id="agent_compat",
        environment_profile=profile,
    )
    envelope = parse_runner_session_init_envelope(
        build_runner_session_init_payload(conversation, server_version="test")
    )
    assert envelope is not None
    assert envelope.snapshot.environment_profile == profile


@pytest.mark.parametrize(
    ("extra_snapshot", "expected"),
    [
        ({}, None),
        ({"environment_profile": None}, None),
        ({"environment_profile": "environment-profile-v1"}, "environment-profile-v1"),
    ],
    ids=["legacy-omitted", "explicit-null", "named-profile"],
)
def test_incoming_envelope_keeps_profile_available_to_runner(
    extra_snapshot: dict[str, str | None], expected: str | None
) -> None:
    envelope = parse_runner_session_init_envelope(
        {
            "session_init": {
                "protocol_version": SESSION_INIT_PROTOCOL_VERSION,
                "server_version": "test",
                "session_id": "conv_compat",
                "agent_id": "agent_compat",
                "snapshot": {"created_at": 10, "updated_at": 11, **extra_snapshot},
            }
        }
    )
    assert envelope is not None
    assert envelope.snapshot.environment_profile == expected
