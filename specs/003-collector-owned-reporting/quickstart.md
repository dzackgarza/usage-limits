# Verify reports

Use the prepared locked environment. Run `just test-file tests/test_collector.py` for the distribution and captured-source regression. Preserve its first failure and verify its assertions after correction.

With the existing Chromium session, compare `usage-ollama --json` and `usage-limits --provider ollama --json` with the settings meters. A credit-only page raises in the first and gives an error snapshot in the second. With a configured DeepSeek key, compare `usage-limits --provider deepseek` to its JSON form. Check every amount in source order. Select `opencode-zen` to check the configured model's health. See [the contract](contracts/report.md).
