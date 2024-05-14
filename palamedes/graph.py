"""Platform dependency graph and failing-step ranking (Version 2, F16, F17)."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PlatformNode:
    """Single node in the Palamedes topology (service, topic, table, dbt model, release)."""

    node_id: str
    kind: str  # service, topic, table, dbt_model, release
    upstream: tuple[str, ...] = ()


@dataclass(frozen=True)
class NodeStatus:
    """Observed health classification for one node in a time window."""

    node_id: str
    state: str  # normal, unusual, silent
    expected_rate: float
    observed_rate: float | None
    error_count: int | None = None


@dataclass(frozen=True)
class RankedStep:
    """Failing-step candidate ordered with earliest upstream root causes first."""

    node_id: str
    kind: str
    state: str
    depth_from_symptom: int
    score: float
    reason: str


def build_default_platform_graph(
    dbt_manifest_edges: Mapping[str, Sequence[str]] | None = None,
    trace_edges: Sequence[tuple[str, str]] | None = None,
) -> dict[str, PlatformNode]:
    """Construct the platform dependency graph from ARCHITECTURE + dbt manifest + traces."""
    base_upstream: dict[str, tuple[str, tuple[str, ...]]] = {
        "replayer": ("service", ()),
        "tx.raw": ("topic", ("replayer",)),
        "validator": ("service", ("tx.raw",)),
        "tx.valid": ("topic", ("validator",)),
        "tx.dlq": ("topic", ("validator",)),
        "scorer": ("service", ("tx.valid",)),
        "tx.scored": ("topic", ("scorer",)),
        "sink": ("service", ("tx.valid", "tx.scored")),
        "raw.transactions": ("table", ("sink",)),
        "ops.scores": ("table", ("sink",)),
        "stg_transactions": ("dbt_model", ("raw.transactions",)),
        "int_account_hour": ("dbt_model", ("stg_transactions",)),
        "mart_hourly_health": ("dbt_model", ("int_account_hour", "ops.scores")),
        "detector": ("service", ("tx.scored",)),
        "filebeat": ("service", ()),
        "elasticsearch": ("service", ("filebeat",)),
        "evidence_collector": (
            "service",
            ("detector", "tx.dlq", "mart_hourly_health", "elasticsearch"),
        ),
        "classifier": ("service", ("evidence_collector",)),
    }

    adj: dict[str, set[str]] = {k: set(v[1]) for k, v in base_upstream.items()}
    kinds: dict[str, str] = {k: v[0] for k, v in base_upstream.items()}

    if dbt_manifest_edges:
        for child, parents in dbt_manifest_edges.items():
            kinds.setdefault(child, "dbt_model")
            adj.setdefault(child, set()).update(parents)
            for p in parents:
                kinds.setdefault(p, "table")
                adj.setdefault(p, set())

    if trace_edges:
        for src, dst in trace_edges:
            kinds.setdefault(src, "service")
            kinds.setdefault(dst, "service")
            adj.setdefault(dst, set()).add(src)
            adj.setdefault(src, set())

    return {
        node_id: PlatformNode(
            node_id=node_id,
            kind=kinds[node_id],
            upstream=tuple(sorted(parents)),
        )
        for node_id, parents in adj.items()
    }


def classify_node_heartbeat(
    node_id: str,
    expected_rate: float,
    observed_rate: float | None,
    error_count: int | None = None,
    drop_threshold: float = 0.25,
    spike_threshold: float = 2.0,
) -> NodeStatus:
    """Mark a node normal, unusual, or silent for the current window (F17)."""
    if observed_rate is None or (expected_rate > 0.0 and observed_rate == 0.0):
        return NodeStatus(
            node_id=node_id,
            state="silent",
            expected_rate=expected_rate,
            observed_rate=observed_rate,
            error_count=error_count,
        )
    if error_count is not None and error_count > 0:
        return NodeStatus(
            node_id=node_id,
            state="unusual",
            expected_rate=expected_rate,
            observed_rate=observed_rate,
            error_count=error_count,
        )
    if expected_rate > 0.0:
        ratio = observed_rate / expected_rate
        if ratio < drop_threshold or ratio > spike_threshold:
            return NodeStatus(
                node_id=node_id,
                state="unusual",
                expected_rate=expected_rate,
                observed_rate=observed_rate,
                error_count=error_count,
            )
    return NodeStatus(
        node_id=node_id,
        state="normal",
        expected_rate=expected_rate,
        observed_rate=observed_rate,
        error_count=error_count,
    )


def rank_failing_steps(
    graph: Mapping[str, PlatformNode],
    statuses: Mapping[str, NodeStatus],
    symptom_node: str = "tx.scored",
) -> list[RankedStep]:
    """Walk backwards from the symptom and rank earliest unusual or silent nodes first."""
    if symptom_node not in graph:
        return []

    visited: dict[str, int] = {symptom_node: 0}
    queue: deque[tuple[str, int]] = deque([(symptom_node, 0)])
    while queue:
        curr, depth = queue.popleft()
        node = graph[curr]
        for parent in node.upstream:
            if parent in graph and parent not in visited:
                visited[parent] = depth + 1
                queue.append((parent, depth + 1))

    candidates: list[RankedStep] = []
    for node_id, depth in visited.items():
        status = statuses.get(node_id)
        if status is None or status.state == "normal":
            continue
        node = graph[node_id]
        # Earliest upstream node has largest depth from symptom; check if upstream is normal
        upstream_abnormal = any(
            (statuses.get(p) is not None and statuses[p].state != "normal") for p in node.upstream
        )
        root_bonus = 20.0 if not upstream_abnormal else 0.0
        silent_bonus = 5.0 if status.state == "silent" else 0.0
        score = root_bonus + silent_bonus + float(depth)
        reason = (
            "silent_no_output"
            if status.state == "silent"
            else (
                "errors_observed"
                if (status.error_count is not None and status.error_count > 0)
                else "rate_anomaly"
            )
        )
        candidates.append(
            RankedStep(
                node_id=node_id,
                kind=node.kind,
                state=status.state,
                depth_from_symptom=depth,
                score=score,
                reason=reason,
            )
        )

    candidates.sort(key=lambda item: item.score, reverse=True)
    return candidates
