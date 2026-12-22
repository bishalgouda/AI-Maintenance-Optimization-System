import json
from app.knowledge import ROOT, Retriever


def evaluate():
    engine = Retriever()
    cases = json.loads((ROOT/"results/retrieval_cases.json").read_text())
    rows = []
    for query,expected in cases:
        found = engine.search(query,"FD001")
        rows.append(dict(query=query,expected=expected,
                    retrieved=[r["id"] for r in found],cosines=[r["similarity"] for r in found]))
    positive = [r for r in rows if r["expected"]]
    negative = [r for r in rows if not r["expected"]]
    metrics = dict(top1=sum(r["retrieved"][:1]==r["expected"] for r in positive)/len(positive),
                   hit_at_3=sum(bool(set(r["retrieved"]) & set(r["expected"])) for r in positive)/len(positive),
                   negative_abstentions=sum(not r["retrieved"] for r in negative),negative_queries=len(negative))
    (ROOT/"results/retrieval_evaluation.json").write_text(json.dumps(dict(metrics=metrics,cases=rows),indent=2))
    print(metrics)


if __name__ == "__main__":
    evaluate()
