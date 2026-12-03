[doc("Default: show available commands")]
[private]
default:
    @just --list

qc-type := "python"

ai_review_ci_schema_version := "1"
ai_review_ci_profile := "python"
ai_review_ci_ref := "main"
ai_review_ci_release_channel := "main"
ai_review_ci_workflow_template_version := "1"
ai_review_ci_local_delegation := "global-justfile"
ai_review_ci_default_branch := "main"

[doc("Prepare the locked project and test environment explicitly.")]
[private]
setup:
    uv sync --frozen --all-groups

[doc("Run the full check suite")]
[private]
check: lint typecheck test

[doc("Run the full CI check suite (delegated to ai-review-ci)")]
[private]
test-ci:
    @just -f ~/ai-review-ci/justfiles/python.just -d . test-ci

[doc("Run the commit-tier QC gate (delegated to ai-review-ci)")]
[private]
test-commit:
    @ai-review-ci local-check --scope staged

[doc("Run the push-tier QC gate (delegated to ai-review-ci)")]
[private]
test-push:
    @ai-review-ci local-check --scope push

[doc("Format and auto-fix")]
[private]
fmt:
    uv run ruff format .
    uv run ruff check --fix .

[doc("Lint only")]
[private]
lint:
    uv run ruff check .

[doc("Type check")]
[private]
typecheck:
    uv run mypy -p usage_limits

[doc("Run explicit broader test acceptance with the prepared environment.")]
[private]
test *ARGS:
    uv run --no-sync pytest {{ARGS}}

[doc("Run one test file or exact pytest node suffix with bounded retained evidence.")]
test-file file case="":
    @ai-test-focus --runner pytest --file {{quote(file)}} {{if case == "" { "" } else { "--case " + quote(case) }}}

[doc("Check formatting and lint for one source file; dependency-wide typing remains in typecheck/CI.")]
[private]
check-file $file:
    #!/usr/bin/env bash
    set -euo pipefail
    test -f "$file"
    logs="$(git rev-parse --path-format=absolute --git-common-dir)/ai-review-ci/check-file"
    mkdir -p "$logs"
    log="$(mktemp "$logs/run-XXXXXX.log")"
    printf 'Selected file: %s\nFull log: %s\n' "$file" "$log" | tee "$log"
    trap 'status=$?; printf "Exit: %s; elapsed: %ss\n" "$status" "$SECONDS" | tee -a "$log"' EXIT
    {
        timeout 60 uv run --no-sync ruff check "$file"
        timeout 60 uv run --no-sync ruff format --check "$file"
    } 2>&1 | tee -a "$log"

[doc("Run credential-independent hosted acceptance (including real local tools)")]
test-hosted:
    uv run python scripts/test_hosted.py

[doc("Run actual configured live-provider acceptance; missing credentials fail")]
test-live *ARGS:
    uv run pytest -m live {{ARGS}}

[doc("Print usage limits as JSON")]
[private]
collect *ARGS:
    uv run usage-limits --json {{ARGS}}

[doc("Print usage limits as a table")]
[private]
table *ARGS:
    uv run usage-limits {{ARGS}}

[doc("List the configured providers")]
[private]
providers *ARGS:
    uv run usage-limits providers list {{ARGS}}

[doc("Run the Claude usage checker")]
[private]
claude *ARGS:
    uv run usage-claude {{ARGS}}

[doc("Run the Codex usage checker")]
[private]
codex *ARGS:
    uv run usage-codex {{ARGS}}

[doc("Run the Antigravity usage checker")]
[private]
antigravity *ARGS:
    uv run usage-antigravity {{ARGS}}

[doc("Run the OpenRouter usage checker")]
[private]
openrouter *ARGS:
    uv run usage-openrouter {{ARGS}}

[doc("Run the Ollama usage checker")]
[private]
ollama *ARGS:
    uv run usage-ollama {{ARGS}}

[doc("Get the current version number")]
[private]
v:
    @uv version | awk '{print $2}'

[doc("Release current state as a patch (default)")]
[private]
release: release-patch

[doc("Release a patch version")]
[private]
release-patch: bump-patch publish
    @gh release create v$(uv version | awk '{print $2}') --generate-notes

[doc("Release a minor version")]
[private]
release-minor: bump-minor publish
    @gh release create v$(uv version | awk '{print $2}') --generate-notes

[doc("Release a major version")]
[private]
release-major: bump-major publish
    @gh release create v$(uv version | awk '{print $2}') --generate-notes

[doc("Default: bump patch, commit, and tag")]
[private]
bump: bump-patch

[doc("Bump patch, commit, and tag")]
[private]
bump-patch: check
    uv version --bump patch
    git add pyproject.toml
    git commit -m "chore: bump version to v$(uv version | awk '{print $2}')"
    git tag v$(uv version | awk '{print $2}')

[doc("Bump minor, commit, and tag")]
[private]
bump-minor: check
    uv version --bump minor
    git add pyproject.toml
    git commit -m "chore: bump version to v$(uv version | awk '{print $2}')"
    git tag v$(uv version | awk '{print $2}')

[doc("Bump major, commit, and tag")]
[private]
bump-major: check
    uv version --bump major
    git add pyproject.toml
    git commit -m "chore: bump version to v$(uv version | awk '{print $2}')"
    git tag v$(uv version | awk '{print $2}')

[doc("Publish: push current branch and tags to trigger GitHub Action")]
[private]
publish:
    git push origin $(git branch --show-current) --tags

[doc("Install default config file (does not overwrite existing)")]
[private]
init-config:
    mkdir -p ~/.config/usage-limits
    test -f ~/.config/usage-limits/config.toml || cp .config/usage-limits/config.toml ~/.config/usage-limits/config.toml

[doc("Build the source and wheel distributions")]
[private]
build:
    uv build
