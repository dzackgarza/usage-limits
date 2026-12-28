"""Abstract base class for all usage-limit providers."""

from __future__ import annotations

import json
import subprocess
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from math import ceil
from pathlib import Path
from typing import cast
from urllib.parse import quote

import requests
from pydantic import JsonValue

from usage_limits.config import settings
from usage_limits.contracts import ProviderSnapshot, SavedResets
from usage_limits.http import retry_after_deadline
from usage_limits.table import ModelAvailability, UsageRow, UsageTable

__all__ = ["ProviderAccount", "UsageProvider"]


def _write_json_atomic[Payload](path: Path, payload: Payload) -> None:
    """Publish complete JSON even when multiple collectors write the same cache."""
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete_on_close=False) as tmp:
        json.dump(payload, tmp)
        tmp.close()
        Path(tmp.name).replace(path)


class UsageProvider[Raw](ABC):
    """Abstract base for all usage-limit providers."""

    slug: str
    name: str
    state_dir: str
    cache_retry_after: bool = False
    cache_ttl_seconds: int = 0
    """How long (in seconds) a cached ``fetch_raw()`` response is considered fresh.
    0 means the cache expires immediately — every call re-fetches."""

    @property
    def ntfy_topic(self) -> str:
        return settings.ntfy.topic

    @property
    def ntfy_server(self) -> str:
        return settings.ntfy.server

    def __init__(self) -> None:
        self._state_path = Path.home() / settings.core.state_dir_base / self.state_dir
        self._state_path.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def fetch_raw(self) -> Raw:
        """Fetch raw usage data from an external API or CLI."""

    @abstractmethod
    def to_rows(self, raw: Raw) -> list[UsageRow]:
        """Convert provider data into uniform usage rows."""

    @abstractmethod
    def provider_name(self) -> str:
        """Return the short display label used in availability views."""

    def should_anchor(self, rows: list[UsageRow]) -> bool:
        """Return True when the provider should anchor an idle usage window."""
        return False

    def notify_always(self, rows: list[UsageRow]) -> None:
        """Send a source-supported observation when applicable."""

    def anchor_command(self) -> list[str] | None:
        """Return the subprocess command used to anchor idle windows."""
        return None

    def metadata(self, raw: Raw, rows: list[UsageRow]) -> Mapping[str, JsonValue]:
        """Return provider-specific structured metadata."""
        return {}

    def saved_resets(self, raw: Raw, *, at: datetime) -> SavedResets | None:
        """Return saved reset counts when the provider reports them."""
        return None

    def availability(self, raw: Raw, rows: list[UsageRow]) -> list[ModelAvailability]:
        """Quota windows alone do not establish access to the service."""
        return []

    def render(self, rows: list[UsageRow], title: str | None = None) -> None:
        """Render the provider rows as a Rich table."""
        UsageTable().render(rows, title=title or self.name)

    def _anchor_window(self, command: list[str]) -> bool:
        """Run the anchoring command inside a temporary directory."""
        with tempfile.TemporaryDirectory() as tmpdir:
            result = subprocess.run(
                command,
                cwd=tmpdir,
                capture_output=True,
                text=True,
                timeout=30,
            )
            return result.returncode == 0

    def _handle_notifications(self, rows: list[UsageRow]) -> None:
        """Schedule an ntfy notification for the blocking reset window."""
        do_notify, blocking_reset = self.should_notify(rows)
        if not do_notify or blocking_reset is None:
            return

        notif_id = self._notification_id(rows)
        if self._notification_scheduled(notif_id):
            print("i  Notification already scheduled")
            return

        success, message = self._schedule_notification(
            reset_dt=blocking_reset,
            summary=f"{self.name} quota exhausted",
            notif_id=notif_id,
            title=f"{self.name} Session Reset",
        )
        if success:
            print(f"i  Notification scheduled for {message}")
        else:
            print(f"i  Failed to schedule notification: {message}")

    def should_notify(self, rows: list[UsageRow]) -> tuple[bool, datetime | None]:
        """Determine if a reset notification should be scheduled."""
        exhausted_resets = [
            row.reset_at
            for row in rows
            if row.is_exhausted and row.reset_at is not None
        ]
        if not exhausted_resets:
            return False, None
        return True, max(exhausted_resets)

    def send_ntfy(
        self,
        title: str,
        message: str,
        priority: str = "high",
        tags: str = "",
        at: str | None = None,
    ) -> tuple[bool, str | None]:
        """Send an ntfy notification immediately or in the future."""
        url = f"{self.ntfy_server}/{self.ntfy_topic}"
        headers: dict[str, str] = {
            "Title": title.encode("latin-1", "ignore").decode("latin-1").strip(),
            "Priority": priority,
        }
        if tags:
            headers["Tags"] = tags
        if at:
            headers["At"] = at
        try:
            response = requests.post(
                url, data=message.encode("utf-8"), headers=headers, timeout=10
            )
            response.raise_for_status()
            return True, None
        except requests.RequestException as error:
            return False, str(error)

    def _schedule_notification(
        self,
        reset_dt: datetime,
        summary: str,
        notif_id: str,
        title: str = "Session Reset",
        tags: str = "white_check_mark,clock",
    ) -> tuple[bool, str]:
        """Schedule an ntfy notification at ``reset_dt`` plus one minute."""
        notify_dt = reset_dt + timedelta(minutes=1)
        at_time = str(int(notify_dt.timestamp()))
        full_tags = f"{tags},notif_id:{notif_id}" if notif_id else tags

        success, error = self.send_ntfy(
            title=title,
            message=f"{self.name} session reset!\n\n{summary}",
            priority="high",
            tags=full_tags,
            at=at_time,
        )
        if success:
            return True, notify_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
        return False, error or "Unknown error"

    def _notification_id(self, rows: list[UsageRow]) -> str:
        """Deterministic notification ID from exhausted rows."""
        exhausted = sorted(
            (int(row.reset_at.timestamp()), row.identifier)
            for row in rows
            if row.is_exhausted and row.reset_at is not None
        )
        if not exhausted:
            return ""
        timestamp, _ = exhausted[-1]
        return f"{self.name.lower().replace(' ', '-')}-{timestamp}"

    def _notification_scheduled(self, notif_id: str) -> bool:
        """Return True if ntfy already has a scheduled message with this ID."""
        if not notif_id:
            return False
        url = f"{self.ntfy_server}/{self.ntfy_topic}/json"
        try:
            response = requests.get(url, params={"poll": "1", "sched": "1"}, timeout=10)
            response.raise_for_status()
            for line in response.text.strip().split("\n"):
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if message.get(
                    "event"
                ) == "message" and f"notif_id:{notif_id}" in message.get("tags", []):
                    return True
        except requests.RequestException:
            pass
        return False

    def _state_file(self, name: str) -> Path:
        """Return the path to a named provider state file."""
        return self._state_path / f"{name}.json"

    def _get_cache_path(self) -> Path:
        """Path to the fetch-result cache file."""
        return self._state_file("_fetch_cache")

    def _read_cache(self, *, ignore_ttl: bool = False) -> tuple[Raw, datetime] | None:
        """Return (raw, last_updated) if a cache entry with data exists, else None.

        An active Retry-After deadline preserves the original HTTP error.
        Other errors and missing data are cache misses.

        When *ignore_ttl* is true the TTL freshness check is skipped,
        allowing stale-but-good data to be inspected.
        """
        path = self._get_cache_path()
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except json.JSONDecodeError:
            return None
        if "error_type" in data:
            if "retry_at" in data:
                remaining = datetime.fromisoformat(data["retry_at"]) - datetime.now(UTC)
                if remaining > timedelta(0):
                    response = requests.Response()
                    response.status_code = data["error_status_code"]
                    response.headers["Retry-After"] = str(ceil(remaining.total_seconds()))
                    raise requests.HTTPError(data["error_message"], response=response)
            return None
        last_updated = datetime.fromisoformat(data["last_updated"])
        if (
            not ignore_ttl
            and (datetime.now(UTC) - last_updated).total_seconds()
            >= self.cache_ttl_seconds
        ):
            return None
        raw = data.get("raw")
        if raw is None:
            return None
        return raw, last_updated

    def _write_cache(self, raw: Raw) -> datetime:
        """Persist raw fetch data with the current timestamp, clearing any prior error.

        Returns ``now``.
        """
        now = datetime.now(UTC)
        _write_json_atomic(
            self._get_cache_path(), {"raw": raw, "last_updated": now.isoformat()}
        )
        return now

    def _write_cache_error(self, exc: BaseException) -> datetime:
        """Persist a fetch failure as an error-only cache entry.

        Never preserve stale quota data or extend a server deadline on read.
        Returns ``now``.
        """
        now = datetime.now(UTC)
        path = self._get_cache_path()

        entry: dict[str, JsonValue] = {
            "raw": None,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
            "last_updated": now.isoformat(),
        }
        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            entry["error_status_code"] = exc.response.status_code
            if self.cache_retry_after and exc.response.status_code == 429:
                deadline = retry_after_deadline(exc.response.headers.get("Retry-After"), now)
                if deadline is not None:
                    entry["retry_at"] = deadline.isoformat()
        _write_json_atomic(path, entry)
        return now

    def _fetch_with_cache(self, *, force: bool = False) -> tuple[Raw, datetime]:
        """Return (raw, last_updated), reading from cache when possible.

        Cached GOOD data is served within TTL to prevent API hammering.
        A forced refresh can bypass a success TTL but must respect Retry-After.
        On live-fetch failure the exception propagates (no stale fallback)
        so the caller can report it accurately.

        Order of preference:
        1. Fresh GOOD cache (within TTL)
        2. Live fetch — persists GOOD data on success, error on failure
        3. Propagate exception — when live fetch fails
        """
        if self.cache_retry_after or (not force and self.cache_ttl_seconds > 0):
            cached = self._read_cache()
            if not force and cached is not None:
                return cached

        try:
            raw = self.fetch_raw()
        except BaseException as exc:
            self._write_cache_error(exc)
            raise

        last_updated = self._write_cache(raw)
        return raw, last_updated


class ProviderAccount[Raw](UsageProvider[Raw], ABC):
    """Provider bound to a specific account.

    Single-account providers use ``account_id="default"``.
    Multi-account providers create one instance per account identifier.
    """

    def __init__(self, account_id: str = "default") -> None:
        super().__init__()
        self.account_id = account_id

    def _get_cache_path(self) -> Path:
        """Path to this account's fetch-result cache file."""
        account_path = self._state_path / quote(self.account_id, safe="")
        account_path.mkdir(parents=True, exist_ok=True)
        return account_path / "_fetch_cache.json"

    def collect_snapshot(
        self, *, notify: bool = False, anchor: bool = False
    ) -> ProviderSnapshot:
        return collect_account(self, notify=notify, anchor=anchor)

    @classmethod
    def resolve_accounts(cls) -> Sequence[ProviderAccount]:
        """Return one ProviderAccount instance per known credential.

        Single-account providers return ``[cls()]``.
        Multi-account providers override to return one per account.
        """
        return [cls()]


def collect_account[Raw](
    reader: ProviderAccount[Raw], *, notify: bool, anchor: bool
) -> ProviderSnapshot:
    """Acquire evidence and publish one account through its approved reader."""
    from usage_limits.registry import FIRST_PARTY_PROVIDER_CLASSES

    if type(reader) not in FIRST_PARTY_PROVIDER_CLASSES:
        raise ValueError(type(reader))
    raw, observed = reader._fetch_with_cache()
    snapshot = _snapshot(reader, raw, observed)
    if anchor and reader.should_anchor(snapshot.rows):
        command = reader.anchor_command()
        if command and reader._anchor_window(command):
            raw, observed = reader._fetch_with_cache(force=True)
            snapshot = _snapshot(reader, raw, observed)

    if notify:
        reader.notify_always(snapshot.rows)
        reader._handle_notifications(snapshot.rows)
    return snapshot


def _snapshot[Raw](
    reader: ProviderAccount[Raw], raw: Raw, observed: datetime
) -> ProviderSnapshot:
    from usage_limits import measurements
    from usage_limits.providers.claude import ClaudeProvider, ClaudeUsageResponse

    if isinstance(reader, ClaudeProvider):
        usage = cast(ClaudeUsageResponse, raw)
        rows = measurements.to_rows(usage)
        availability: list[ModelAvailability] = []
        resets: SavedResets | None = measurements.saved_resets(usage, at=datetime.now(UTC))
        metadata: Mapping[str, JsonValue] = {}
    else:
        rows = reader.to_rows(raw)
        availability = reader.availability(raw, rows)
        resets = reader.saved_resets(raw, at=datetime.now(UTC))
        metadata = reader.metadata(raw, rows)
    if not rows and reader.slug not in {"deepseek", "opencode-zen", "chatgpt-pro", "claude-console"}:
        raise ValueError(f"{reader.name} reported no usage windows")
    return ProviderSnapshot(
        provider=reader.slug,
        display_name=reader.name,
        account=reader.account_id,
        status="ok",
        rows=rows,
        availability=availability,
        saved_resets=resets,
        metadata={**metadata, "last_updated": observed.isoformat()},
    )
