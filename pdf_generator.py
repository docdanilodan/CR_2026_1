from __future__ import annotations
from datetime import datetime
from .engine import EngineResult
from .legacy_renderer import CRData, BankRow, Report45

class CongruityError(RuntimeError): pass


def _it_period(p: str) -> str:
    months=["gen","feb","mar","apr","mag","giu","lug","ago","set","ott","nov","dic"]
    try:
        y,m=p.split("-"); return f"{months[int(m)-1]} {y}"
    except Exception:return p


def generate_pdf(result: EngineResult, allow_blocked: bool=False) -> bytes:
    if result.blocked and not allow_blocked:
        msgs="; ".join(x.message for x in result.audit if x.severity=="ERROR")
        raise CongruityError("Generazione bloccata dal controllo di congruita: "+msgs)
    latest=result.by_period[-1] if result.by_period else {"period":"","operating_accorded":0,"used":0,"overdrawn":0}
    d=CRData(company=result.company or "SOGGETTO NON RICONOSCIUTO", location=result.location or "", census_code=result.census_code or "", period_from=_it_period(result.periods[0]) if result.periods else "nessun dato", period_to=_it_period(result.periods[-1]) if result.periods else "nessun dato", generated_at=datetime.now().strftime("%d-%m-%Y"), score=result.score)
    d.banks=[BankRow(b["bank"],b["operating_accorded"],b["used"],b["overdrawn"],0,0) for b in result.banks_latest]
    gmap={x["bank"]:x for x in result.guarantees_latest}
    for b in d.banks:
        g=gmap.get(b.bank,{}); b.garanzia_valore=g.get("value",0); b.garantito=g.get("guaranteed_amount",0)
    # Ripartizione per forma tecnica non inventata: il renderer riceve solo totale omogeneo disponibile.
    d.autoliquidanti_accordato=latest.get("operating_accorded",0); d.autoliquidanti_utilizzato=latest.get("used",0)
    d.scadenza_accordato=d.scadenza_utilizzato=d.revoca_accordato=0; d.revoca_utilizzato=latest.get("overdrawn",0)
    d.requests=[[x.get("intermediary",""),x.get("request_date",""),x.get("observed_period",""),x.get("request_type",""),x.get("reason","")] for x in result.requests]
    return Report45(d).generate()
