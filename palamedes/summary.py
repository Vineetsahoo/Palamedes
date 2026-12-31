"""Safe plain-language summary generator using only fixed evidence numbers (F26)."""

from __future__ import annotations

from palamedes.schema import EvidenceRecord, IncidentRecord


def summarize_incident_plain_language(
    incident: IncidentRecord,
    evidence: EvidenceRecord,
) -> str:
    """Produce a factual summary strictly from numeric EvidenceRecord and IncidentRecord fields.

    Never reads raw log text or event payloads so prompt-injection via logs is impossible.
    """
    parts: list[str] = [
        (
            f"Incident {incident.incident_id} opened at {incident.opened_at.isoformat()} "
            f"via trigger '{incident.trigger}'."
        ),
        f"Current verdict ({incident.stage}): {incident.verdict.replace('_', ' ')}.",
    ]

    if incident.reasons:
        parts.append("Measured reasons: " + ", ".join(incident.reasons) + ".")

    metrics_notes: list[str] = []
    if evidence.invalid_rate is not None:
        metrics_notes.append(f"invalid_rate={evidence.invalid_rate:.3f}")
    if evidence.duplicate_rate is not None:
        metrics_notes.append(f"duplicate_rate={evidence.duplicate_rate:.3f}")
    if evidence.alert_rate_ratio is not None:
        metrics_notes.append(f"alert_rate_ratio={evidence.alert_rate_ratio:.2f}x")
    if evidence.top_account_share is not None:
        metrics_notes.append(f"top_account_share={evidence.top_account_share:.2%}")
    if evidence.volume_ratio is not None:
        metrics_notes.append(f"volume_ratio={evidence.volume_ratio:.2f}x")
    if evidence.score_jsd is not None:
        metrics_notes.append(f"score_jsd={evidence.score_jsd:.3f}")
    if evidence.alerts_removed is not None:
        metrics_notes.append(f"alerts_removed={evidence.alerts_removed:.2%}")

    if evidence.share_left is not None:
        metrics_notes.append(f"share_left={evidence.share_left:.2%}")

    if metrics_notes:
        parts.append("Evidence metrics: " + "; ".join(metrics_notes) + ".")

    if evidence.unavailable:
        missing = ", ".join(f"{k} ({v})" for k, v in sorted(evidence.unavailable.items()))
        parts.append(f"Missing signals: {missing}.")

    if "attack" in incident.verdict:
        parts.append(
            "Action: fraud team review required; technical issues never suppress attack alerts."
        )

    return " ".join(parts)
