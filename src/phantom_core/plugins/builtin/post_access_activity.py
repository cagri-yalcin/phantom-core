"""P-5: a burst of post-access activity on one asset by one actor.

Distinct from the compromise chain (P-4), which requires preceding failed
logins. This rule fires on unusual activity volume alone, so an actor who
already holds valid credentials is still visible. At least one event in the
burst must be severity 3 or above, which keeps routine file churn out.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from phantom_core.domain.windows import sliding_window_hits
from phantom_core.domain.models import Event, Finding, Stage
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

RULE_ID = "P-5"
DEFAULT_THRESHOLD = 3
DEFAULT_MIN_SEVERITY = 3


class PostAccessActivityPlugin(BasePlugin):
    plugin_id = "post_access_activity"
    rule_ids = (RULE_ID,)
    version = "1.0.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        if not events:
            return ()

        configured = self.setting("correlation.stages.post_access")
        post_access_types = (
            {str(t) for t in configured}
            if isinstance(configured, (list, tuple))
            else {"file_changed", "error", "privilege_change"}
        )
        threshold = int(
            self.setting("correlation.post_access_threshold", DEFAULT_THRESHOLD)
            or DEFAULT_THRESHOLD
        )
        min_severity = int(
            self.setting("correlation.post_access_min_severity", DEFAULT_MIN_SEVERITY)
            or DEFAULT_MIN_SEVERITY
        )
        window = timedelta(seconds=int(self.setting("correlation.window_seconds", 300) or 300))

        groups: dict[tuple[str, str], list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type in post_access_types:
                groups.setdefault((event.actor, event.asset_id), []).append(event)

        findings: list[Finding] = []
        for actor, asset in sorted(groups):
            for cluster in sliding_window_hits(groups[(actor, asset)], threshold, window):
                if max(e.severity for e in cluster) < min_severity:
                    continue
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                kinds = sorted({e.event_type for e in cluster})
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=(
                            f"Post-access activity burst on {asset} by '{actor}': "
                            f"{len(cluster)} events ({', '.join(kinds)}) within {int(span)}s"
                        ),
                        evidence=evidence,
                        details={
                            "actor": actor,
                            "asset_id": asset,
                            "count": len(cluster),
                            "threshold": threshold,
                            "span_seconds": span,
                            "stage": Stage.POST_ACCESS.value,
                            "max_severity": max(e.severity for e in cluster),
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)
