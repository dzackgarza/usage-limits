# Implementation plan for collector-owned reporting

[Feature 003](spec.md) · main · 2026-12-12

## Summary

The collector resolves the approved account, invokes that reader's cache and acquisition, interprets its typed evidence and constructs the report. All callers share this path. Check evidence before notifications or anchoring and check the fresh acquisition after anchoring.

## Technical context

Python 3.12+, importlib.metadata, Pydantic, Rich and pytest in the existing Linux CLI and library. Keep account-local raw caches and existing transport and login clients. Scope includes every registered reader and version 1 JSON consumers. The request gives no performance target.

## Constitution check

U1–U3 require exact source values, typed boundaries and original errors. U4 binds third-party names to trusted readers under FR-001. U5 requires captured responses through real readers. U6 and U7 retain JSON, account identity and failure invalidation. Feature 001 now requires balance-only display when no grants exist. E1–E3 apply throughout.

## Project structure and acceptance

1. Commit the failing boundary regression first. Use actual distribution metadata and a captured Claude cache. Retain the focused runner log and distinguish assertions from setup errors.
2. Close the extension boundary and centralize acquisition and publication in registry.py and base.py. Update contracts.py for account identity. Verify the discovery regression through both collection interfaces.
3. Interpret balances, probes and estimates with their approved readers and rendering.py. Prove exact JSON, availability and terminal output from verified inputs. Remove the DeepSeek ceiling and update consumers in the same unit. Validate the complete DeepSeek response strictly through the typed boundary so `is_available` must be a JSON Boolean, source balance strings remain exact, and malformed evidence fails before a successful snapshot.
4. Use one measured percentage rule in table.py and all quota readers. Validate window evidence, preserve optional windows and reset behavior, and remove unsupported availability claims. Prove each changed source rule. Update setup and extension documentation.

Use the public focused selector in [quickstart](quickstart.md). Native commits and pushes own their assigned hook checks. Hosted CI owns credential-independent acceptance and typing. Live proof uses the existing selected service boundary when acquisition or authentication changes.
