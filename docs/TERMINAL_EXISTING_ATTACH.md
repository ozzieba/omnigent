# Existing-only terminal attachment

Automation that must use an already-running terminal can connect to:

```
/v1/sessions/{session_id}/resources/terminals/{terminal_id}/attach-existing?read_only=true
```

The public server and runner both implement this separate WebSocket route. The
server forwards the same route to the runner. It never substitutes `/attach`
when the runner lacks support, so mixed-version deployments fail closed.

## Contract

| Condition | Result |
| --- | --- |
| Live ordinary terminal, `read_only=true` | READ access; output through the existing binary terminal bridge; binary input discarded |
| Live ordinary terminal, `read_only=false` | OWNER access; normal binary input and terminal control protocol |
| Missing, stopped or stale terminal | Close 4404; no registry close, recovery, replacement or native startup |
| `tmux_start_on_attach=True` | Close 4404 before attaching to tmux |
| Unsupported server or runner | Handshake/proxy failure; no fallback to the ordinary route |

The new route never schedules native cost-popup replay. Read-only attachment
also leaves the runner's client-interaction bookkeeping alone. Output uses the
existing bridge, including its best-effort initial pane capture; neither this
route nor a bounded client read promises a complete or atomic terminal screen.

A deferred-start terminal is rejected even if a browser previously attached to
it. Its flag remains set and tmux attachment can trigger the framework's
`client-attached` hook. A liveness preflight cannot prove the hook inert. The
ordinary `/attach` route, including its direct loopback listener, retains its
existing recovery and deferred-start behavior.

This does not add terminals or change session APIs. The endpoint keeps the
same authentication, session authorization, WebSocket origin policy and tmux
wire format as ordinary attachment. Interactive callers remain responsible for
the bytes/control messages they explicitly send.

## Verification

Run the focused route and regression tests:

```sh
uv sync --frozen --extra all --group dev
uv run --no-sync pytest -q tests/server/routes/test_terminal_attach.py tests/runner/test_terminal_resource_attach_ws.py
uv run --no-sync pytest -q tests/e2e/test_terminal_attach_existing.py
```

The end-to-end tests require tmux. They start two loopback test applications and
private temporary tmux sockets, launch only a local Python echo process, and
clean up their processes. No provider credentials, provider turns or existing
user sessions are used. They prove output and input reach the same live pane,
then verify the existing-only route cannot release a deferred process while the
ordinary UI route still can.

For deployment qualification, require the server and each participating runner
to contain this route before enabling an automation client. Confirm the private
echo/deferred-start tests pass on the target host through the normal approved
workflow. Do not probe a user terminal to test deferred-start refusal.
