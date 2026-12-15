# Verify the OAuth client migration

Use the prepared locked environment with `uv sync --frozen --all-groups`.

Focused checks during unit work:

- `just test-file tests/test_claude.py`
- `just test-file tests/test_codex.py`
- `just test-file tests/test_antigravity.py`
- `just test-file tests/test_login_wizard.py`
- `just test-file tests/test_oauth.py` (after unit 4 recreates the application-boundary test file)
- `just check-file <changed python file>`

Real local receiver and loopback HTTP exchange tests use captured provider-shaped responses and reopen saved credentials through `CredentialStore`. Live selected provider flows run only where credentials are configured; a missing prerequisite is setup failure, not success evidence. Broader hosted/live acceptance remains at the milestone/CI boundary.
