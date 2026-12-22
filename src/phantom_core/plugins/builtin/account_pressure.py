"""P-8: failed logins of one account, counted across all assets.

P-1 and P-6 count per account *and* asset, so guesses that are spread over many
machines were not added up anywhere (AIL-033). This rule counts what P-6 counts,
with the same window and threshold, for the account as a whole.

A cluster that P-6 already reports on one asset is left to P-6.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import timedelta

from phantom_core.domain.models import Event, Finding
from phantom_core.domain.windows import sliding_window_hits
from phantom_core.plugins.base import BasePlugin
from phantom_core.plugins.builtin.sustained_pressure import (
    DEFAULT_THRESHOLD,
    DEFAULT_WINDOW_SECONDS,
)
from phantom_core.ports import AnalysisContext

RULE_ID = "P-8"


class AccountPressurePlugin(BasePlugin):
    plugin_id = "account_pressure"
    rule_ids = (RULE_ID,)
    version = "1.0.0"

    def analyze(self, events: Sequence[Event], ctx: AnalysisContext) -> Sequence[Finding]:
        window = timedelta(
            seconds=self.int_setting(
                "correlation.sustained_window_seconds", DEFAULT_WINDOW_SECONDS
            )
        )
        threshold = self.int_setting("correlation.sustained_threshold", DEFAULT_THRESHOLD)

        by_actor: dict[str, list[Event]] = {}
        for event in sorted(events, key=lambda e: e.sort_key):
            if event.event_type == "login_failed":
                by_actor.setdefault(event.actor, []).append(event)

        findings: list[Finding] = []
        for actor in sorted(by_actor):
            for cluster in sliding_window_hits(by_actor[actor], threshold, window):
                per_asset = Counter(e.asset_id for e in cluster)
                if len(per_asset) < 2 or self._seen_by_p6(cluster, threshold, window):
                    continue
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_ID, evidence),
                        rule_id=RULE_ID,
                        plugin=self.plugin_id,
                        title=(
                            f"Account '{actor}' tried on {len(per_asset)} assets: "
                            f"{len(cluster)} failures over {span / 60:.0f} minutes"
                        ),
                        evidence=evidence,
                        details={
                            "actor": actor,
                            "count": len(cluster),
                            "threshold": threshold,
                            "distinct_assets": len(per_asset),
                            "max_per_asset": max(per_asset.values()),
                            "span_seconds": span,
                        },
                    )
                )
        findings.sort(key=lambda f: f.finding_id)
        return tuple(findings)

    @staticmethod
    def _seen_by_p6(cluster: Sequence[Event], threshold: int, window: timedelta) -> bool:
        by_asset: dict[str, list[Event]] = {}
        for event in cluster:
            by_asset.setdefault(event.asset_id, []).append(event)
        return any(sliding_window_hits(group, threshold, window) for group in by_asset.values())
