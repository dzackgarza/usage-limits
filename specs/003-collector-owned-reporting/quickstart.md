# Verify reports

Use the prepared locked environment. Run `just test-file tests/test_collector.py` for the distribution and captured-source regression. Preserve its first failure and verify its assertions after correction.

With a configured DeepSeek key, compare `usage-limits --provider deepseek` to its JSON form. Check every amount in source order. Select `opencode-zen` to check the configured model's health. See [the contract](contracts/report.md).
