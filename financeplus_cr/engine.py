from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field, asdict
from datetime import datetime
from .models import ParsedCR

@dataclass
class AuditIssue:
    severity: str
    code: str
    message: str

@dataclass
class EngineResult:
    company: str
    location: str
    census_code: str
    periods: list[str]
    by_period: list[dict]
    banks_latest: list[dict]
    guarantees_latest: list[dict]
    rankings: dict
    trends: dict
    anomalies: list[dict]
    score: int
    rating: str
    blocked: bool
    audit: list[AuditIssue]=field(default_factory=list)
    requests: list[dict]=field(default_factory=list)
    rectifications: list[dict]=field(default_factory=list)

    def to_dict(self):
        d=asdict(self); return d


def _trend(values: list[float]) -> str:
    if len(values)<2: return "non determinabile"
    first,last=values[0],values[-1]
    scale=max(abs(first),abs(last),1)
    delta=(last-first)/scale
    if delta>0.05:return "in aumento"
    if delta<-0.05:return "in diminuzione"
    return "stabile"


def calculate(parsed: ParsedCR, strict: bool=True) -> EngineResult:
    audit=[]
    ex=[x for x in parsed.exposures if x.period and x.intermediary]
    periods=sorted({x.period for x in ex})[-36:]
    if not periods: audit.append(AuditIssue("ERROR","NO_PERIODS","Nessun periodo quantitativo valido"))
    for x in ex:
        vals=[x.accorded,x.operating_accorded,x.used,x.guaranteed,x.overdrawn,x.average_balance]
        if any(v<0 for v in vals): audit.append(AuditIssue("ERROR","NEGATIVE",f"Importo negativo: {x.intermediary} {x.period}"))
        if x.accorded and x.operating_accorded>x.accorded*1.001: audit.append(AuditIssue("ERROR","OPERATING_GT_ACCORDED",f"Accordato operativo superiore all'accordato: {x.intermediary} {x.period}"))
        if x.overdrawn and x.operating_accorded and x.used <= x.operating_accorded and x.overdrawn > 1: audit.append(AuditIssue("WARNING","OVERDRAW_INCONSISTENT",f"Sconfino non coerente con utilizzato/accordato: {x.intermediary} {x.period}"))
    period_rows=[]
    for p in periods:
        rows=[x for x in ex if x.period==p]
        op=sum(x.operating_accorded for x in rows); used=sum(x.used for x in rows); over=sum(x.overdrawn for x in rows)
        sat=(used/op*100) if op>0 else None
        if sat is not None and sat>500: audit.append(AuditIssue("ERROR","SATURATION_OUTLIER",f"Saturazione {sat:.1f}% nel periodo {p}"))
        period_rows.append({"period":p,"operating_accorded":op,"used":used,"overdrawn":over,"saturation":sat,"banks":len({x.intermediary for x in rows})})
    latest=periods[-1] if periods else ""
    agg=defaultdict(lambda: defaultdict(float))
    for x in ex:
        if x.period==latest:
            a=agg[x.intermediary]; a["accorded"]+=x.accorded; a["operating_accorded"]+=x.operating_accorded; a["used"]+=x.used; a["overdrawn"]+=x.overdrawn; a["guaranteed"]+=x.guaranteed
    banks=[]
    for bank,a in agg.items():
        sat=a["used"]/a["operating_accorded"]*100 if a["operating_accorded"] else None
        banks.append({"bank":bank,**a,"saturation":sat})
    guarantees=defaultdict(lambda:{"value":0.0,"guaranteed_amount":0.0})
    for g in parsed.guarantees:
        if g.period==latest:
            guarantees[g.intermediary]["value"]+=g.value; guarantees[g.intermediary]["guaranteed_amount"]+=g.guaranteed_amount
    guarantees_latest=[{"bank":k,**v} for k,v in guarantees.items()]
    rankings={
        "operating_accorded":sorted(banks,key=lambda r:r["operating_accorded"],reverse=True),
        "used":sorted(banks,key=lambda r:r["used"],reverse=True),
        "overdrawn":sorted(banks,key=lambda r:r["overdrawn"],reverse=True),
        "guarantees":sorted(guarantees_latest,key=lambda r:r["guaranteed_amount"],reverse=True),
    }
    anomalies=[]; penalty=0
    if any(r["overdrawn"]>0 for r in period_rows): anomalies.append({"code":"OVERDRAWN","severity":"medium","message":"Sconfini rilevati"}); penalty+=8
    if any(r["saturation"] is not None and r["saturation"]>=100 for r in period_rows): anomalies.append({"code":"SATURATION_100","severity":"high","message":"Saturazione almeno pari al 100%"}); penalty+=12
    elif any(r["saturation"] is not None and r["saturation"]>=90 for r in period_rows): anomalies.append({"code":"SATURATION_90","severity":"medium","message":"Saturazione superiore al 90%"}); penalty+=6
    if parsed.rectifications: anomalies.append({"code":"RECTIFICATIONS","severity":"medium","message":"Rettifiche presenti"}); penalty+=5
    if len(parsed.information_requests)>=4: anomalies.append({"code":"MANY_REQUESTS","severity":"low","message":"Numerose richieste di prima informazione"}); penalty+=4
    blocked=any(i.severity=="ERROR" for i in audit) if strict else False
    score=max(0,100-penalty)
    rating="AAA" if score>=95 else "AA" if score>=85 else "A" if score>=75 else "BBB" if score>=65 else "BB" if score>=50 else "B/C"
    trends={k:_trend([r[k] for r in period_rows]) for k in ("operating_accorded","used","overdrawn")}
    return EngineResult(parsed.company,parsed.location,parsed.census_code,periods,period_rows,banks,guarantees_latest,rankings,trends,anomalies,score,rating,blocked,audit,[asdict(x) for x in parsed.information_requests],[asdict(x) for x in parsed.rectifications])
