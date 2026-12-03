"""Read-only provider signatures for member and society observations."""

from collections.abc import Awaitable, Callable
from typing import Any

MetricsSnapshot = Callable[[], dict[str, Any]]

MailStatsProvider = Callable[[str], Awaitable[dict[str, Any]]]

ReputationProvider = Callable[[str], Awaitable[dict[str, Any]]]

OrphanMailProvider = Callable[[], Awaitable[dict[str, Any]]]
