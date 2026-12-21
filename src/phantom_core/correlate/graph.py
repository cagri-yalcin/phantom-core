"""Event-graph correlation.

Why a graph instead of ``groupby``: a single grouping key sees one relation at a
time. Grouping by actor splits password spraying into per-actor noise that never
reaches a threshold; grouping by asset splits lateral movement into unrelated
findings. The graph carries both edge kinds at once, so both patterns fall out of
one structure (ARCHITECTURE section 6).

Determinism: events are processed in ``(timestamp, event_id)`` order and every
component is named after its smallest ``event_id``. No set or dict iteration
order can reach the output.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta

from phantom_core.domain.models import Event, Finding, Incident, Stage
from phantom_core.domain.windows import distinct_actor_windows, distinct_asset_windows
from phantom_core.ports import AnalysisContext

DEFAULT_WINDOW_SECONDS = 300
DEFAULT_FAILED_LOGIN_THRESHOLD = 3
DEFAULT_SPRAY_DISTINCT_ACTORS = 5
DEFAULT_LATERAL_DISTINCT_ASSETS = 3
DEFAULT_LATERAL_WINDOW_SECONDS = 600
#: An asset counts toward lateral movement only if this actor reached it at most
#: this many times in the analysed data. Habitual machines do not count.
DEFAULT_LATERAL_RARE_MAX_ACCESSES = 2
#: Upper bound on how long one correlated session may run before it is cut.
#: Without this, a continuously active asset merges into a single giant
#: incident and every finding inherits its stage depth.
DEFAULT_MAX_SESSION_SECONDS = 86_400

RULE_FAILED_LOGIN_BURST = "P-1"
RULE_LATERAL_MOVEMENT = "P-2"
RULE_PASSWORD_SPRAYING = "P-3"
RULE_COMPROMISE_CHAIN = "P-4"
RULE_FLEET_SPRAYING = "P-7"
DEFAULT_SPRAY_FLEET_DISTINCT_ACTORS = 8
DEFAULT_SPRAY_FLEET_DISTINCT_ASSETS = 2
DEFAULT_SPRAY_BENIGN_SUCCESS_RATIO = 0.6


class UnionFind:
    """Disjoint-set over event indices, with union by size and path halving."""

    __slots__ = ("_parent", "_size")

    def __init__(self, count: int) -> None:
        self._parent = list(range(count))
        self._size = [1] * count

    def find(self, item: int) -> int:
        parent = self._parent
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(self, left: int, right: int) -> None:
        a, b = self.find(left), self.find(right)
        if a == b:
            return
        if self._size[a] < self._size[b]:
            a, b = b, a
        self._parent[b] = a
        self._size[a] += self._size[b]

    def groups(self) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {}
        for item in range(len(self._parent)):
            out.setdefault(self.find(item), []).append(item)
        return out


def _stage_map(ctx: AnalysisContext) -> dict[str, Stage]:
    """Invert the configured stage -> event-type mapping."""
    configured = ctx.setting("correlation.stages")
    mapping: dict[str, Stage] = {}
    if isinstance(configured, Mapping):
        for stage_name, types in configured.items():
            try:
                stage = Stage(str(stage_name))
            except ValueError:
                continue
            if isinstance(types, Iterable) and not isinstance(types, (str, bytes)):
                for event_type in types:
                    mapping[str(event_type)] = stage
    if not mapping:
        mapping = {
            "login_failed": Stage.RECON_ACCESS,
            "login_success": Stage.ACCESS,
            "file_changed": Stage.POST_ACCESS,
            "error": Stage.POST_ACCESS,
            "privilege_change": Stage.POST_ACCESS,
        }
    return mapping


def _int_setting(ctx: AnalysisContext, key: str, default: int) -> int:
    value = ctx.setting(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _float_setting(ctx: AnalysisContext, key: str, default: float) -> float:
    value = ctx.setting(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class GraphCorrelator:
    """Builds incidents from an event graph and derives cross-event findings."""

    plugin_id = "graph_correlator"
    version = "1.0.0"

    def correlate(
        self, events: Sequence[Event], ctx: AnalysisContext
    ) -> tuple[tuple[Incident, ...], tuple[Finding, ...]]:
        if not events:
            return (), ()

        ordered = sorted(events, key=lambda e: e.sort_key)
        stages = _stage_map(ctx)
        window = timedelta(
            seconds=_int_setting(ctx, "correlation.window_seconds", DEFAULT_WINDOW_SECONDS)
        )
        max_session = timedelta(
            seconds=_int_setting(
                ctx, "correlation.max_session_seconds", DEFAULT_MAX_SESSION_SECONDS
            )
        )

        incidents = self._build_incidents(ordered, stages, window, max_session)
        incident_of: dict[str, str] = {}
        for incident in incidents:
            for event_id in incident.event_ids:
                incident_of[event_id] = incident.incident_id

        findings: list[Finding] = []
        # P-1 (contract minimum) lives in the failed_login_threshold plugin, so the
        # same rule is never produced twice. The correlator owns only the patterns
        # that need the graph: P-2, P-3 and P-4.
        findings.extend(self._password_spraying(ordered, ctx, window, incident_of))
        findings.extend(self._fleet_spraying(ordered, ctx, window, incident_of))
        findings.extend(self._lateral_movement(ordered, ctx, stages, incident_of))
        findings.extend(self._compromise_chains(ordered, ctx, stages, window, incident_of))
        findings.sort(key=lambda f: (f.rule_id, f.finding_id))
        return incidents, tuple(findings)

    # ------------------------------------------------------------------ graph

    def _build_incidents(
        self,
        ordered: Sequence[Event],
        stages: Mapping[str, Stage],
        window: timedelta,
        max_session: timedelta,
    ) -> tuple[Incident, ...]:
        """Link events sharing an actor or an asset within the window, then group.

        Linking consecutive events per key turns the window into sessionisation:
        an idle gap longer than the window starts a new incident. ``max_session``
        bounds a continuously active key so one incident cannot swallow a day.
        """
        union = UnionFind(len(ordered))
        buckets: dict[str, list[int]] = {}
        for index, event in enumerate(ordered):
            buckets.setdefault(f"actor:{event.actor}", []).append(index)
            # Asset edges only between failed logins. On a busy server some
            # event happens every few seconds, so linking *every* event that
            # shares an asset chains the whole estate into one incident: the
            # 100k-event benchmark produced a single incident of 91,415 events,
            # and every finding inherited its stage depth. The only pattern that
            # needs a cross-actor asset edge is spraying, which is failed logins.
            if stages.get(event.event_type) is Stage.RECON_ACCESS:
                buckets.setdefault(f"asset:{event.asset_id}", []).append(index)

        for key in sorted(buckets):
            indices = buckets[key]
            session_start = ordered[indices[0]].timestamp
            for previous, current in zip(indices, indices[1:], strict=False):
                gap = ordered[current].timestamp - ordered[previous].timestamp
                if gap <= window and ordered[current].timestamp - session_start <= max_session:
                    union.union(previous, current)
                else:
                    session_start = ordered[current].timestamp

        incidents: list[Incident] = []
        for members in union.groups().values():
            members.sort()
            group = [ordered[i] for i in members]
            event_ids = tuple(sorted(e.event_id for e in group))
            present = {stages.get(e.event_type, Stage.OTHER) for e in group}
            incidents.append(
                Incident(
                    incident_id=f"INC-{event_ids[0]}",
                    actors=frozenset(e.actor for e in group),
                    assets=frozenset(e.asset_id for e in group),
                    started_at=group[0].timestamp,
                    ended_at=group[-1].timestamp,
                    stages=tuple(sorted(present, key=lambda s: s.value)),
                    event_ids=event_ids,
                )
            )
        incidents.sort(key=lambda i: (i.started_at, i.incident_id))
        return tuple(incidents)

    # --------------------------------------------------------------- patterns

    def _password_spraying(
        self,
        ordered: Sequence[Event],
        ctx: AnalysisContext,
        window: timedelta,
        incident_of: Mapping[str, str],
    ) -> list[Finding]:
        """P-3: one asset, many distinct actors failing. Invisible to per-actor grouping."""
        threshold = _int_setting(
            ctx, "correlation.spray_distinct_actors", DEFAULT_SPRAY_DISTINCT_ACTORS
        )
        per_asset: dict[str, list[Event]] = {}
        for event in ordered:
            if event.event_type == "login_failed":
                per_asset.setdefault(event.asset_id, []).append(event)

        ratio = _float_setting(
            ctx, "correlation.spray_benign_success_ratio", DEFAULT_SPRAY_BENIGN_SUCCESS_RATIO
        )

        findings: list[Finding] = []
        for asset in sorted(per_asset):
            for cluster in distinct_actor_windows(per_asset[asset], threshold, window):
                benign, observed_ratio = self._looks_like_a_shared_terminal(
                    cluster, ordered, window, ratio
                )
                if benign:
                    continue
                actors = sorted({e.actor for e in cluster})
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_PASSWORD_SPRAYING, evidence),
                        rule_id=RULE_PASSWORD_SPRAYING,
                        plugin=self.plugin_id,
                        title=(
                            f"Password spraying on {asset}: {len(actors)} distinct actors "
                            f"failed within {int(span)}s"
                        ),
                        evidence=evidence,
                        incident_id=incident_of.get(evidence[0]),
                        details={
                            "asset_id": asset,
                            "distinct_actors": len(actors),
                            "threshold": threshold,
                            "count": len(cluster),
                            "span_seconds": span,
                            "recovery_ratio": round(observed_ratio, 3),
                        },
                    )
                )
        return findings

    @staticmethod
    def _looks_like_a_shared_terminal(
        cluster: Sequence[Event],
        ordered: Sequence[Event],
        window: timedelta,
        ratio: float,
    ) -> tuple[bool, float]:
        """Distinguish a shared terminal from spraying by what happened next.

        Actor count alone cannot tell the two apart: six staff mistyping on one
        shared machine looks exactly like six accounts being sprayed. What
        separates them is the outcome. People who mistyped their own password
        then log in successfully; an attacker guessing other people's passwords
        mostly does not.

        Returns the verdict and the observed success ratio, so the decision can
        be reported rather than applied invisibly.
        """
        failing_actors = {e.actor for e in cluster}
        if not failing_actors:
            return False, 0.0
        assets = {e.asset_id for e in cluster}
        cluster_end = cluster[-1].timestamp
        recovered = {
            e.actor
            for e in ordered
            if e.event_type == "login_success"
            and e.actor in failing_actors
            and e.asset_id in assets
            and cluster[0].timestamp <= e.timestamp <= cluster_end + window
        }
        observed = len(recovered) / len(failing_actors)
        return observed >= ratio, observed

    def _fleet_spraying(
        self,
        ordered: Sequence[Event],
        ctx: AnalysisContext,
        window: timedelta,
        incident_of: Mapping[str, str],
    ) -> list[Finding]:
        """P-7: spraying spread thin across several assets.

        P-3 counts distinct actors per asset, so an attacker who keeps each
        asset below that threshold stays invisible to it. Raising the P-3
        threshold would not help - the attack is defined by its spread, not its
        depth. This rule looks at the estate instead, and requires more than one
        asset so a single-asset spray stays a P-3 finding rather than two.
        """
        actor_threshold = _int_setting(
            ctx,
            "correlation.spray_fleet_distinct_actors",
            DEFAULT_SPRAY_FLEET_DISTINCT_ACTORS,
        )
        asset_threshold = _int_setting(
            ctx,
            "correlation.spray_fleet_distinct_assets",
            DEFAULT_SPRAY_FLEET_DISTINCT_ASSETS,
        )
        ratio = _float_setting(
            ctx, "correlation.spray_benign_success_ratio", DEFAULT_SPRAY_BENIGN_SUCCESS_RATIO
        )
        failures = [e for e in ordered if e.event_type == "login_failed"]

        findings: list[Finding] = []
        for cluster in distinct_actor_windows(failures, actor_threshold, window):
            assets = sorted({e.asset_id for e in cluster})
            if len(assets) < asset_threshold:
                continue
            benign, observed_ratio = self._looks_like_a_shared_terminal(
                cluster, ordered, window, ratio
            )
            if benign:
                continue
            actors = sorted({e.actor for e in cluster})
            evidence = tuple(e.event_id for e in cluster)
            span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
            findings.append(
                Finding(
                    finding_id=Finding.make_id(RULE_FLEET_SPRAYING, evidence),
                    rule_id=RULE_FLEET_SPRAYING,
                    plugin=self.plugin_id,
                    title=(
                        f"Fleet-wide password spraying: {len(actors)} actors across "
                        f"{len(assets)} assets within {int(span)}s"
                    ),
                    evidence=evidence,
                    incident_id=incident_of.get(evidence[0]),
                    details={
                        "distinct_actors": len(actors),
                        "distinct_assets": len(assets),
                        "actor_threshold": actor_threshold,
                        "asset_threshold": asset_threshold,
                        "count": len(cluster),
                        "span_seconds": span,
                        "recovery_ratio": round(observed_ratio, 3),
                    },
                )
            )
        return findings

    def _lateral_movement(
        self,
        ordered: Sequence[Event],
        ctx: AnalysisContext,
        stages: Mapping[str, Stage],
        incident_of: Mapping[str, str],
    ) -> list[Finding]:
        """P-2: one actor reaching several assets that are new to them, within minutes.

        The first version counted distinct assets over the whole input. On a
        realistic day almost every user logs in to two or three of their usual
        machines, and the 100k-event benchmark returned 598 false alarms. A time
        window alone did not fix it: it produced 1,461, because busy users hop
        between their *usual* three or four machines within minutes all day.

        What separates the two is novelty. An intruder reaches machines once
        each; a user returns to the same machines dozens of times. So an asset
        counts toward this rule only when the actor reached it rarely in the
        analysed data, and the rule fires when several such assets are reached
        within a short window. Novelty is computed from the input itself, so the
        rule stays a pure function of its data (no stored history).

        Known blind spot: a compromised account used *heavily* on the new
        machines makes them look habitual. Cross-run first-seen history would
        close it, and needs the baseline store that is off by default (ADR-7).
        """
        threshold = _int_setting(
            ctx, "correlation.lateral_distinct_assets", DEFAULT_LATERAL_DISTINCT_ASSETS
        )
        window = timedelta(
            seconds=_int_setting(
                ctx, "correlation.lateral_window_seconds", DEFAULT_LATERAL_WINDOW_SECONDS
            )
        )
        rare_max = _int_setting(
            ctx, "correlation.lateral_rare_max_accesses", DEFAULT_LATERAL_RARE_MAX_ACCESSES
        )
        per_actor: dict[str, list[Event]] = {}
        for event in ordered:
            if stages.get(event.event_type) is Stage.ACCESS:
                per_actor.setdefault(event.actor, []).append(event)

        findings: list[Finding] = []
        for actor in sorted(per_actor):
            accesses = per_actor[actor]
            visits: dict[str, int] = {}
            for event in accesses:
                visits[event.asset_id] = visits.get(event.asset_id, 0) + 1
            novel = [e for e in accesses if visits[e.asset_id] <= rare_max]
            for cluster in distinct_asset_windows(novel, threshold, window):
                assets = sorted({e.asset_id for e in cluster})
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_LATERAL_MOVEMENT, evidence),
                        rule_id=RULE_LATERAL_MOVEMENT,
                        plugin=self.plugin_id,
                        title=(
                            f"Lateral movement: '{actor}' reached {len(assets)} rarely used "
                            f"assets within {int(span)}s ({', '.join(assets)})"
                        ),
                        evidence=evidence,
                        incident_id=incident_of.get(evidence[0]),
                        details={
                            "actor": actor,
                            "distinct_assets": len(assets),
                            "threshold": threshold,
                            "count": len(cluster),
                            "span_seconds": span,
                            "rare_max_accesses": rare_max,
                        },
                    )
                )
        return findings

    def _compromise_chains(
        self,
        ordered: Sequence[Event],
        ctx: AnalysisContext,
        stages: Mapping[str, Stage],
        window: timedelta,
        incident_of: Mapping[str, str],
    ) -> list[Finding]:
        """P-4: failed logins, then a success, then activity. The ordered three-stage chain."""
        threshold = _int_setting(
            ctx, "correlation.failed_login_threshold", DEFAULT_FAILED_LOGIN_THRESHOLD
        )
        per_pair: dict[tuple[str, str], list[Event]] = {}
        for event in ordered:
            per_pair.setdefault((event.actor, event.asset_id), []).append(event)

        findings: list[Finding] = []
        for actor, asset in sorted(per_pair):
            series = per_pair[(actor, asset)]
            for position, event in enumerate(series):
                if stages.get(event.event_type) is not Stage.ACCESS:
                    continue
                preceding = [
                    e
                    for e in series[:position]
                    if stages.get(e.event_type) is Stage.RECON_ACCESS
                    and event.timestamp - e.timestamp <= window
                ]
                if len(preceding) < threshold:
                    continue
                following = [
                    e
                    for e in series[position + 1 :]
                    if stages.get(e.event_type) is Stage.POST_ACCESS
                    and e.timestamp - event.timestamp <= window
                ]
                if not following:
                    continue
                cluster = [*preceding, event, *following]
                evidence = tuple(e.event_id for e in cluster)
                span = (cluster[-1].timestamp - cluster[0].timestamp).total_seconds()
                findings.append(
                    Finding(
                        finding_id=Finding.make_id(RULE_COMPROMISE_CHAIN, evidence),
                        rule_id=RULE_COMPROMISE_CHAIN,
                        plugin=self.plugin_id,
                        title=(
                            f"Compromise chain on {asset}: '{actor}' failed "
                            f"{len(preceding)}x, then succeeded, then {len(following)} "
                            f"post-access events"
                        ),
                        evidence=evidence,
                        incident_id=incident_of.get(evidence[0]),
                        details={
                            "actor": actor,
                            "asset_id": asset,
                            "failed_before": len(preceding),
                            "post_access_events": len(following),
                            "count": len(cluster),
                            "threshold": threshold,
                            "span_seconds": span,
                            "stage_count": 3,
                        },
                    )
                )
        return findings


def reference_time_of(events: Sequence[Event]) -> datetime:
    """Latest event time. Scoring uses this instead of the wall clock (ADR-6)."""
    return max(e.timestamp for e in events)
