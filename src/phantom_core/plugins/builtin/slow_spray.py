"""P-9: password spraying on one asset over hours instead of minutes.

Over two hours the number of failing accounts alone says little: on an ordinary
day of the benchmark up to 26 people mistype their password on one server in
that time. What they do next separates them. They get in. Counting only accounts
that did *not* log in to the same asset within the correlation window after
failing, the ordinary maximum is 8.

A cluster that is fast enough for P-3 is left to P-3.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from datetime import datetime, timedelta

from phantom_core.domain.models import Event, Finding
from phantom_core.domain.windows import distinct_actor_windows
from phantom_core.plugins.base import BasePlugin
from phantom_core.plugins.builtin.sustained_pressure import DEFAULT_WINDOW_SECONDS
from phantom_core.ports import AnalysisContext

RULE_ID = "P-9"
DEFAULT_DISTINCT_ACTORS = 12


class SlowSprayPlugin(BasePlugin):
    plugin_id = "slow_spray"
    rule_ids = (RULE_ID,)
    version = "1.0.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        long_window = timedelta(
            seconds=self.int_setting(
                "correlation.sustained_window_seconds", DEFAULT_WINDOW_SECONDS
            )
        )
        short_window = timedelta(seconds=self.int_setting("correlation.window_seconds", 300))
        threshold = self.int_setting(
            "correlation.slow_spray_distinct_actors", DEFAULT_DISTINCT_ACTORS
        )
        fast = self.int_setting("correlation.spray_distinct_actors", 5)

        logins: dict[tuple[str, str], list[datetime]] = {}
        failures: dict[str, list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type == "login_success":
                logins.setdefault((event.actor, event.asset_id), []).append(event.timestamp)
            elif event.event_type == "login_failed":
                failures.setdefault(event.asset_id, []).append(event)

        def got_in(event: Event) -> bool:
            times = logins.get((event.actor, event.asset_id), [])
            after = bisect_left(times, event.timestamp)
            return after < len(times) and times[after] <= event.timestamp + short_window

        findings: list[Finding] = []
        for asset in sorted(failures):
            locked_out = [e for e in failures[asset] if not got_in(e)]
            for cluster in distinct_actor_windows(locked_out, threshold, long_window):
                if distinct_actor_windows(cluster, fast, short_window):
                    continue
                actors = {e.actor for e in cluster}
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=(
                            f"Slow password spraying on {asset}: {len(actors)} accounts failed "
                            f"and never got in, over {span / 60:.0f} minutes"
                        ),
                        evidence=evidence,
                        details={
                            "asset_id": asset,
                            "distinct_actors": len(actors),
                            "count": len(cluster),
                            "threshold": threshold,
                            "span_seconds": span,
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)
