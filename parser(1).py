from __future__ import annotations
import io, json, re
from datetime import datetime
from pathlib import Path
from typing import Iterable
import pandas as pd
from pypdf import PdfReader
from .models import ParsedCR, Exposure, Guarantee, InformationRequest, Rectification

MONTHS = {"gennaio":1,"febbraio":2,"marzo":3,"aprile":4,"maggio":5,"giugno":6,"luglio":7,"agosto":8,"settembre":9,"ottobre":10,"novembre":11,"dicembre":12,
          "gen":1,"feb":2,"mar":3,"apr":4,"mag":5,"giu":6,"lug":7,"ago":8,"set":9,"ott":10,"nov":11,"dic":12}
BANK_WORDS = ("BANCA","BANCO","BCC","CREDITO COOPERATIVO","FACTOR","FACTORING","LEASING","FINANZIARIA","INTERMEDIARIO","MEDIOCREDITO","SGR","S.P.A","SPA","SOCIETA' PER AZIONI","SOCIETA COOPERATIVA")
REJECT = ("NUMERO VERDE","CHIAMANDO","WWW.","PAGINA ","BANCA D'ITALIA","CENTRALE DEI RISCHI","LE INFORMAZIONI","AVVERTENZE","NOTA METODOLOGICA","SERVIZIO CLIENTI","TEL.","TELEFONO")
FACILITY_MAP = {
    "autoliquid": "autoliquidanti", "revoca": "a revoca", "scadenza": "a scadenza", "leasing": "leasing",
    "firma": "crediti di firma", "sofferen": "sofferenze", "derivat": "derivati", "factoring": "factoring",
}
CATEGORY_MAP = {"rischi autoliquidanti":"rischi autoliquidanti","rischi a scadenza":"rischi a scadenza","rischi a revoca":"rischi a revoca","sofferenze":"sofferenze","garanzie ricevute":"garanzie ricevute","crediti di firma":"crediti di firma"}


def _amount(s: str) -> float:
    s=s.strip().replace("€","").replace(" ","")
    if not s: return 0.0
    if "," in s and "." in s: s=s.replace(".","").replace(",",".")
    elif "," in s: s=s.replace(",",".")
    else: s=s.replace(".","")
    try: return float(re.sub(r"[^0-9.\-]","",s) or 0)
    except ValueError: return 0.0


def _period(text: str) -> str | None:
    m=re.search(r"\b(gen(?:naio)?|feb(?:braio)?|mar(?:zo)?|apr(?:ile)?|mag(?:gio)?|giu(?:gno)?|lug(?:lio)?|ago(?:sto)?|set(?:tembre)?|ott(?:obre)?|nov(?:embre)?|dic(?:embre)?)\s+(20\d{2})\b",text,re.I)
    if not m: return None
    return f"{int(m.group(2)):04d}-{MONTHS[m.group(1).lower()]:02d}"


def _valid_bank(line: str) -> bool:
    u=re.sub(r"\s+"," ",line.upper()).strip(" :-")
    return 4 <= len(u) <= 180 and any(w in u for w in BANK_WORDS) and not any(x in u for x in REJECT) and not re.search(r"\b800\b|\b199\b",u)


def _facility(text: str) -> str:
    u=text.lower()
    for k,v in FACILITY_MAP.items():
        if k in u: return v
    return "non classificata"


def _category(text: str) -> str:
    u=text.lower()
    for k,v in CATEGORY_MAP.items():
        if k in u: return v
    return _facility(text)


def extract_pages(data: bytes, filename: str) -> list[str]:
    ext=Path(filename).suffix.lower()
    if ext==".pdf":
        return [(p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages]
    if ext in {".txt",".csv"}: return [data.decode("utf-8",errors="ignore")]
    if ext in {".xlsx",".xls"}:
        sheets=pd.read_excel(io.BytesIO(data),sheet_name=None,dtype=str)
        return [df.fillna("").to_csv(index=False) for df in sheets.values()]
    if ext==".json": return [data.decode("utf-8",errors="ignore")]
    raise ValueError("Formato non supportato")


def parse_bytes(data: bytes, filename: str) -> ParsedCR:
    if Path(filename).suffix.lower()==".json":
        obj=json.loads(data.decode("utf-8"))
        out=ParsedCR(company=obj.get("company",""),location=obj.get("location",""),census_code=obj.get("census_code",""),source_name=filename)
        out.exposures=[Exposure(**x) for x in obj.get("exposures",[])]
        out.guarantees=[Guarantee(**x) for x in obj.get("guarantees",[])]
        out.information_requests=[InformationRequest(**x) for x in obj.get("information_requests",[])]
        out.rectifications=[Rectification(**x) for x in obj.get("rectifications",[])]
        return out
    pages=extract_pages(data,filename)
    out=ParsedCR(source_name=filename)
    full="\n".join(pages)
    m=re.search(r"(?:soggetto della visura|denominazione|intestatario)\s*[:\-]?\s*\n?([A-Z0-9&'\.\- ]{4,100}(?:S\.?R\.?L\.?|S\.?P\.?A\.?|SOCIETA[^\n]{0,30}))",full,re.I)
    if m: out.company=re.sub(r"\s+"," ",m.group(1)).strip().upper()
    m=re.search(r"\b(\d{10,16})\b",full)
    if m: out.census_code=m.group(1)
    current_period=None; current_bank=None
    metric_re=re.compile(r"(accordato operativo|accordato|utilizzato|garantito|sconfinamento|sconfino|saldo medio)\s*[:\-]?\s*(?:€\s*)?([\-0-9\.]+(?:,[0-9]{1,2})?)",re.I)
    for pno,page in enumerate(pages,1):
        lines=[re.sub(r"\s+"," ",x).strip() for x in page.splitlines() if x.strip()]
        for i,line in enumerate(lines):
            per=_period(line)
            if per: current_period=per
            if _valid_bank(line): current_bank=line.upper().strip(" :-")
            u=line.upper()
            if "PRIMA INFORMAZIONE" in u:
                date=re.search(r"\b\d{2}/\d{2}/20\d{2}\b",line)
                out.information_requests.append(InformationRequest(current_bank or "INTERMEDIARIO NON IDENTIFICATO",date.group(0) if date else "",current_period or "","PRIMA INFORMAZIONE",line, pno))
            if "RETTIF" in u:
                out.rectifications.append(Rectification(current_period or "",current_bank or "",line,pno))
            if "GARANZ" in u and current_bank:
                vals=[_amount(x) for x in re.findall(r"(?:€\s*)?([0-9][0-9\.]*,[0-9]{0,2}|[0-9][0-9\.]*)",line)]
                if vals:
                    out.guarantees.append(Guarantee(current_period or "",current_bank,line,max(vals),vals[-1],"COINTEST" in u,pno))
            found=list(metric_re.finditer(line))
            if found and current_bank and current_period:
                ex=Exposure(current_period,current_bank,_category(line),_facility(line),source_page=pno,raw_text=line)
                for mm in found:
                    key=mm.group(1).lower(); val=_amount(mm.group(2))
                    if key=="accordato": ex.accorded=val
                    elif key=="accordato operativo": ex.operating_accorded=val
                    elif key=="utilizzato": ex.used=val
                    elif key=="garantito": ex.guaranteed=val
                    elif key in {"sconfinamento","sconfino"}: ex.overdrawn=val
                    elif key=="saldo medio": ex.average_balance=val
                out.exposures.append(ex)
    if not out.exposures: out.warnings.append("Nessuna riga quantitativa riclassificata automaticamente")
    if not out.company: out.warnings.append("Denominazione non riconosciuta")
    return out
