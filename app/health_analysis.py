"""Read-time historical analysis, limited to data available at the selected cycle."""
from statistics import mean


def health(assessment, trend=None):
    details = assessment.deviations
    values = [abs(s["z_score"]) for s in details.get("sensors", []) if s.get("z_score") is not None]
    if not values or "elevated_risk" not in details:
        return None
    penalties = {"risk": round(50 * assessment.failure_score, 2),
                 "anomaly": 25 if assessment.anomaly else 0,
                 "deviation": round(5 * min(5, max(values)), 2)}
    score = round(100 - sum(penalties.values()), 1)
    priority = "elevated" if details["elevated_risk"] else "attention" if assessment.anomaly else "routine"
    if trend and priority == "routine" and (trend["rising_risk"] or any(s["flagged"] for s in trend["sensors"])):
        priority = "attention"
    status = "critical" if score < 40 else "watch" if score < 75 else "stable"
    return dict(score=score, status=status, priority=priority, penalties=penalties,
                policy="fd001-health-v1", human_review_required=True)


def trends(window):
    """Compare two adjacent five-assessment means without using future rows."""
    if len(window) < 10 or len({a.model_version for a, cycle in window}) != 1:
        return None
    if window[-1][1] - window[0][1] != 9:
        return None
    rows = [a for a, cycle in window]
    delta = mean(a.failure_score for a in rows[5:]) - mean(a.failure_score for a in rows[:5])
    sensors = []
    for sensor in rows[-1].deviations.get("sensors", []):
        key = sensor["feature"]
        values = [next((s["z_score"] for s in a.deviations.get("sensors", [])
                        if s["feature"] == key), None) for a in rows]
        if None in values:
            continue
        before, after = mean(values[:5]), mean(values[5:])
        sensors.append(dict(feature=key, name=sensor["name"], change_z=round(after-before, 3),
                            recent_mean_z=round(after, 3), flagged=abs(after)>=2 and abs(after)-abs(before)>=0.5))
    return dict(first_cycle=window[0][1], last_cycle=window[-1][1], risk_delta=round(delta, 4),
                rising_risk=delta >= 0.1, sensors=sensors)


def review_plan(assessment, trend, evidence):
    """Only curated citations can support a proposed educational review step."""
    summary = health(assessment, trend)
    if summary is None:
        return None
    reasons = []
    if assessment.deviations["elevated_risk"]:
        reasons.append("The 30-cycle risk score reached its trained decision threshold.")
    if assessment.anomaly:
        reasons.append("The anomaly score reached its early-life cutoff.")
    if trend and trend["rising_risk"]:
        reasons.append("Mean risk rose by at least 0.10 over two five-cycle windows.")
    flagged = [s["name"] for s in trend["sensors"] if s["flagged"]] if trend else []
    if flagged:
        reasons.append("Persistent deviation increased for " + ", ".join(flagged) + ".")
    priority = summary["priority"]
    curated = [e for e in evidence if not e.get("uploaded")]
    return dict(priority=priority, reasons=reasons or ["Neither model raised a flag and no trend trigger was observed."],
                trend=trend, health=summary, human_review_required=True,
                review_type=("inspection" if reasons else "preventive review") if curated else None,
                steps=[dict(citation=e["evidence_id"],text=e["excerpt"]) for e in curated[:2]])
