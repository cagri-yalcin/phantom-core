"""P-1: the data contract's minimum correlation rule.

"At least three ``login_failed`` events for the same actor and asset within five
minutes form a related finding." Implemented as a true sliding time window, not
as a chain of gaps: three events four minutes apart span eight minutes and do
*not* satisfy the rule as written.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import timedelta

from phantom_core.domain.windows import sliding_window_hits
from phantom_core.domain.models import Event, Finding
from phantom_core.plugins.base import BasePlugin
from phantom_core.ports import AnalysisContext

RULE_ID = "P-1"


class FailedLoginThresholdPlugin(BasePlugin):
    plugin_id = "failed_login_threshold"
    rule_ids = (RULE_ID,)
    version = "1.0.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        if not events:
            return ()

        threshold = int(self.setting("correlation.failed_login_threshold", 3) or 3)
        window = timedelta(seconds=int(self.setting("correlation.window_seconds", 300) or 300))

        groups: dict[tuple[str, str], list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type == "login_failed":
                groups.setdefault((event.actor, event.asset_id), []).append(event)

        findings: list[Finding] = []
        for actor, asset in sorted(groups):
            for cluster in sliding_window_hits(groups[(actor, asset)], threshold, window):
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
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
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)
