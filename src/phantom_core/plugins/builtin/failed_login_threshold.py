"""P-1: the data contract's minimum correlation rule.

"At least three ``login_failed`` events for the same actor and asset within five
minutes form a related finding." Implemented as a true sliding time window, not
as a chain of gaps: three events four minutes apart span eight minutes and do
*not* satisfy the rule as written.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from datetime import timedelta
from itertools import pairwise

from phantom_core.domain.models import Event, Finding
from phantom_core.domain.windows import sliding_window_hits
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

RULE_ID = "P-1"


def failure_run(failures: Sequence[Event], logins: Sequence[Event]) -> tuple[int, int]:
    """Longest run of failures with no login between them, and logins in between.

    A login counts as "between" only when it is strictly later than one failure
    and strictly earlier than the next. Logs often have one-second resolution;
    with equal timestamps the order is unknown, and unknown must not make a
    burst look harmless.
    """
    times = [e.timestamp for e in logins]
    longest = current = 1
    between = 0
    for previous, following in pairwise(failures):
        first = bisect_right(times, previous.timestamp)
        inside = bisect_left(times, following.timestamp) - first
        if inside > 0:
            between += inside
            current = 1
        else:
            current += 1
            longest = max(longest, current)
    return longest, between


class FailedLoginThresholdPlugin(BasePlugin):
    plugin_id = "failed_login_threshold"
    rule_ids = (RULE_ID,)
    version = "1.1.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        if not events:
            return ()

        threshold = self.int_setting("correlation.failed_login_threshold", 3)
        window = timedelta(seconds=self.int_setting("correlation.window_seconds", 300))

        groups: dict[tuple[str, str], list[Event]] = {}
        logins: dict[tuple[str, str], list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type == "login_failed":
                groups.setdefault((event.actor, event.asset_id), []).append(event)
            elif event.event_type == "login_success":
                logins.setdefault((event.actor, event.asset_id), []).append(event)

        findings: list[Finding] = []
        for actor, asset in sorted(groups):
            for cluster in sliding_window_hits(groups[(actor, asset)], threshold, window):
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                longest, between = failure_run(cluster, logins.get((actor, asset), ()))
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=(
                            f"{len(cluster)} failed logins for '{actor}' on {asset} "
                            f"within {int(span)}s"
                        ),
                        evidence=evidence,
                        details={
                            "actor": actor,
                            "asset_id": asset,
                            "count": len(cluster),
                            "threshold": threshold,
                            "span_seconds": span,
                            "longest_failure_run": longest,
                            "logins_between": between,
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)
