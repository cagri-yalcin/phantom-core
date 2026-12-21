"""P-6: sustained failed-login pressure over a long window.

P-1 implements the data contract literally: three failures inside five minutes.
A patient attacker simply waits six minutes between attempts and is never
visible to it, which the detection-quality harness showed as a missed detection
on ``adversarial_slow_brute_force``.

Loosening P-1 would have been the wrong fix: it is the contract rule and a wider
window there would raise false positives on ordinary retry behaviour. This is a
second, separate rule with its own window and its own, much higher threshold:
volume over hours rather than burst rate over minutes.

This plugin was added without changing a single file in ``core``, ``domain`` or
``api`` - only this module and one line of configuration. That is US-06.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from phantom_core.domain.models import Event, Finding
from phantom_core.domain.windows import sliding_window_hits
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

RULE_ID = "P-6"
DEFAULT_WINDOW_SECONDS = 7_200
DEFAULT_THRESHOLD = 15


class SustainedPressurePlugin(BasePlugin):
    plugin_id = "sustained_pressure"
    rule_ids = (RULE_ID,)
    version = "1.0.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        if not events:
            return ()

        window_seconds = int(
            self.setting("correlation.sustained_window_seconds", DEFAULT_WINDOW_SECONDS)
            or DEFAULT_WINDOW_SECONDS
        )
        threshold = int(
            self.setting("correlation.sustained_threshold", DEFAULT_THRESHOLD)
            or DEFAULT_THRESHOLD
        )
        window = timedelta(seconds=window_seconds)

        groups: dict[tuple[str, str], list[Event]] = {}
        for candidate in sorted(events, key=lambda e: e.sort_key):
            if candidate.event_type == "login_failed":
                groups.setdefault((candidate.actor, candidate.asset_id), []).append(candidate)

        findings: list[Finding] = []
        for actor, asset in sorted(groups):
            for cluster in sliding_window_hits(groups[(actor, asset)], threshold, window):
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                per_hour = len(cluster) / max(span / 3600.0, 1 / 60.0)
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=(
                            f"Sustained failed-login pressure on {asset} against '{actor}': "
                            f"{len(cluster)} failures over {span / 60:.0f} minutes"
                        ),
                        evidence=evidence,
                        details={
                            "actor": actor,
                            "asset_id": asset,
                            "count": len(cluster),
                            "threshold": threshold,
                            "span_seconds": span,
                            "failures_per_hour": round(per_hour, 2),
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)
