# Antigravity OAuth profiles

Native Antigravity sessions normally reuse the signed-in account in `~/.gemini`.
Set `OMNIGENT_ANTIGRAVITY_AUTH_DIR` on the Omnigent host process to select a
separate file-backed Google OAuth profile without changing the host's home
directory or its original login:

```sh
export OMNIGENT_ANTIGRAVITY_AUTH_DIR=/absolute/path/to/second-account/.gemini
omnigent host --server https://your-omnigent.example
```

The directory must already contain a readable, nonempty
`antigravity-cli/antigravity-oauth-token` or `oauth_creds.json`. Complete the
normal AGY sign-in for that profile before selecting it. Keychain-only logins
cannot be moved this way. An invalid selected directory stops the launch with a
clear error; it does not silently use another account.

Omnigent copies only the OAuth files, `google_accounts.json`, and the two
`installation_id` markers into its private per-session Gemini directory.
Copies are written atomically with mode `0600`. Optional account markers absent
from the selected profile are removed from the session copy, preventing a new
profile from inheriting the previous account's identity. The original profile
and `~/.gemini` stay untouched. Plugins and skills still come from the real home.

An explicit OAuth profile takes precedence over `GEMINI_API_KEY` for native AGY
terminals. Omnigent removes that key from those terminal processes only; other
harnesses retain their environment. The selector is forwarded from the CLI to
its host daemon and from the host to its runners. A running host service needs
the selector in its service environment and a restart to apply it.

The selection applies when an AGY terminal is launched. A running terminal keeps
its existing account until it is restarted. Unset the variable to return to the
default login and the normal API-key behavior.

## Sharing a login across hosts

Provision the selected profile through your existing private credential
distribution mechanism and set the selector on each host. This avoids an
interactive sign-in on each node. Protect both the source profile and its
replicas as credentials; never commit their contents to git.

This setting selects a credential source. It does not synchronize refreshes
back from session copies or provide credential failover itself. Deployments
that replicate profiles must manage refresh ownership and delivery separately.

## Verify

Create a new Antigravity session on the configured host and ask for a short
response without tool calls. Check the native terminal's account indicator and
the response in Omnigent. Then verify the original `~/.gemini` login still works
when AGY is launched directly without the selector.
