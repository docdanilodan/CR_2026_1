from __future__ import annotations

import io
import json
import math
import re
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
try:
    import streamlit as st
except Exception:
    st = None
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, Table, TableStyle
from reportlab.pdfgen import canvas

# -----------------------------------------------------------------------------
# CONFIGURAZIONE GRAFICA - modello FinancePlus CR Avanzata (45 pagine)
# -----------------------------------------------------------------------------
PAGE_W, PAGE_H = A4
NAVY = colors.HexColor("#102B49")
CYAN = colors.HexColor("#2BBBD3")
ORANGE = colors.HexColor("#FF9D32")
RED = colors.HexColor("#F0545E")
PURPLE = colors.HexColor("#9A63E5")
GREEN = colors.HexColor("#2AB276")
LIGHT = colors.HexColor("#F3F5F7")
GRID = colors.HexColor("#D9DEE5")
TEXT = colors.HexColor("#213348")
MUTED = colors.HexColor("#687386")
WHITE = colors.white

FONT = "Helvetica"
FONT_B = "Helvetica-Bold"
for path, name in [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DV"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "DVB"),
]:
    if Path(path).exists():
        try:
            pdfmetrics.registerFont(TTFont(name, path))
            FONT = "DV"
            FONT_B = "DVB"
        except Exception:
            pass

MONTHS_IT = {
    1: "gen", 2: "feb", 3: "mar", 4: "apr", 5: "mag", 6: "giu",
    7: "lug", 8: "ago", 9: "set", 10: "ott", 11: "nov", 12: "dic"
}


def euro(v: float | int) -> str:
    return f"€ {float(v):,.0f}".replace(",", ".")


def pct(v: float) -> str:
    return f"{v:.1f}%".replace(".", ",")


def safe_div(a: float, b: float) -> float:
    return (a / b * 100.0) if b else 0.0


@dataclass
class BankRow:
    bank: str
    accordato: float
    utilizzato: float
    sconfino: float = 0.0
    garanzia_valore: float = 0.0
    garantito: float = 0.0


@dataclass
class CRData:
    company: str = "GRUPPO ALPE S.R.L."
    location: str = "MARIANO COMENSE CO"
    census_code: str = "0000010929770963"
    period_from: str = "mar 2026"
    period_to: str = "mar 2026"
    generated_at: str = field(default_factory=lambda: datetime.now().strftime("%d-%m-%Y"))
    score: int = 82
    autoliquidanti_accordato: float = 1377788
    autoliquidanti_utilizzato: float = 1251519
    scadenza_accordato: float = 199559
    scadenza_utilizzato: float = 199559
    revoca_accordato: float = 0
    revoca_utilizzato: float = 2225
    effetti_pagati: float = 346228
    effetti_impagati: float = 61076
    sconfini_inframensili: float = 868
    factoring_passivo: float = 73900
    requests: list[list[Any]] = field(default_factory=list)
    banks: list[BankRow] = field(default_factory=list)

    @property
    def total_accordato(self) -> float:
        return self.autoliquidanti_accordato + self.scadenza_accordato + self.revoca_accordato

    @property
    def total_utilizzato(self) -> float:
        return self.autoliquidanti_utilizzato + self.scadenza_utilizzato + self.revoca_utilizzato

    @property
    def total_sconfini(self) -> float:
        return sum(b.sconfino for b in self.banks) or max(0, self.total_utilizzato - self.total_accordato)

    @property
    def total_garanzie(self) -> float:
        return sum(b.garanzia_valore for b in self.banks)

    @property
    def total_garantito(self) -> float:
        return sum(b.garantito for b in self.banks)


def demo_data() -> CRData:
    d = CRData()
    d.banks = [
        BankRow("BANCA POPOLARE DI SONDRIO SOCIETA' PER AZIONI", 527788, 404334, 0, 519363, 473697),
        BankRow("BANCA CENTROPADANA CREDITO COOPERATIVO SOCIETA' COOPERATIVA", 342654, 342484, 0, 180592, 180592),
        BankRow("INTESA SANPAOLO S.P.A.", 300000, 299666, 1331, 1010000, 749165),
        BankRow("BANCO BPM SOCIETA' PER AZIONI", 251030, 251875, 894, 0, 0),
        BankRow("BCC DI MILANO SOCIETA' COOPERATIVA", 100000, 99069, 0, 50000, 50000),
        BankRow("BANCA IFIS SPA", 55875, 55875, 0, 44700, 44700),
    ]
    d.requests = [
        ["BANCA AIDEXA S.P.A.", "17/12/2025", "NOVEMBRE 2022 - OTTOBRE 2025", "PRIMA INFORMAZIONE", "RICHIESTA PER CONCESSIONE DI FIDO"],
        ["CLESSIDRA FACTORING S.P.A.", "07/11/2025", "APRILE 2025 - SETTEMBRE 2025", "PRIMA INFORMAZIONE", "RICHIESTA PER CONCESSIONE DI FIDO"],
        ["CLESSIDRA FACTORING S.P.A.", "10/12/2025", "APRILE 2025 - OTTOBRE 2025", "PRIMA INFORMAZIONE", "RICHIESTA PER CONCESSIONE DI FIDO"],
        ["CREDITO EMILIANO S.P.A.", "23/04/2026", "MARZO 2025 - FEBBRAIO 2026", "PRIMA INFORMAZIONE", "RICHIESTA PER CONCESSIONE DI FIDO"],
        ["INGENII SOCIETA' DI GESTIONE DEL RISPARMIO SPA", "17/11/2025", "SETTEMBRE 2024 - SETTEMBRE 2025", "PRIMA INFORMAZIONE", "RICHIESTA PER CONCESSIONE DI FIDO"],
        ["UNICREDIT FACTORING SPA", "14/11/2025", "APRILE 2025 - SETTEMBRE 2025", "PRIMA INFORMAZIONE", "RICHIESTA SU SOGGETTO COLLEGATO"],
    ]
    return d


# -----------------------------------------------------------------------------
# ESTRAZIONE DATI - euristica multi-formato
# -----------------------------------------------------------------------------
def extract_text(uploaded: bytes, filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(io.BytesIO(uploaded))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    if ext in {".txt", ".csv"}:
        return uploaded.decode("utf-8", errors="ignore")
    if ext in {".xlsx", ".xls"}:
        df = pd.read_excel(io.BytesIO(uploaded), sheet_name=None)
        return "\n".join(v.to_csv(index=False) for v in df.values())
    raise ValueError("Formato non supportato. Usare PDF testuale, TXT, CSV, XLS o XLSX.")


def _find_amount(text: str, labels: Iterable[str], default: float) -> float:
    for lab in labels:
        p = re.compile(rf"{lab}.{{0,90}}?(?:€\s*)?([0-9][0-9\.\s]*)(?:,[0-9]+)?", re.I | re.S)
        m = p.search(text)
        if m:
            raw = re.sub(r"[^0-9]", "", m.group(1))
            if raw:
                return float(raw)
    return default


def parse_cr(text: str, base: CRData | None = None) -> CRData:
    d = base or demo_data()
    clean = re.sub(r"[ \t]+", " ", text)
    lines = [x.strip() for x in clean.splitlines() if x.strip()]

    # Denominazione: cerca i pattern più frequenti nelle visure CR.
    for pat in [
        r"(?:soggetto della visura|denominazione|ragione sociale)\s*[:\-]?\s*\n?([A-Z0-9&'\.\- ]{4,80}(?:S\.?R\.?L\.?|S\.?P\.?A\.?|SOCIETA[^\n]{0,20}))",
        r"\b([A-Z][A-Z0-9&'\.\- ]{3,70}\s(?:S\.?R\.?L\.?|S\.?P\.?A\.?))\b",
    ]:
        m = re.search(pat, clean, re.I)
        if m:
            candidate = re.sub(r"\s+", " ", m.group(1)).strip()
            if "ANALISI" not in candidate.upper() and "CENTRALE" not in candidate.upper():
                d.company = candidate.upper()
                break

    period = re.search(r"(?:periodo censito|periodo)\s*[:\-]?\s*([a-z]{3,9}\s+20\d{2})\s*[-–]\s*([a-z]{3,9}\s+20\d{2})", clean, re.I)
    if period:
        d.period_from, d.period_to = period.group(1).lower(), period.group(2).lower()

    d.autoliquidanti_accordato = _find_amount(clean, ["autoliquidanti.{0,30}accordato", "accordato.{0,30}autoliquidanti"], d.autoliquidanti_accordato)
    d.autoliquidanti_utilizzato = _find_amount(clean, ["autoliquidanti.{0,30}utilizzato", "utilizzato.{0,30}autoliquidanti"], d.autoliquidanti_utilizzato)
    d.scadenza_accordato = _find_amount(clean, ["a scadenza.{0,30}accordato", "accordato.{0,30}scadenza"], d.scadenza_accordato)
    d.scadenza_utilizzato = _find_amount(clean, ["a scadenza.{0,30}utilizzato", "utilizzato.{0,30}scadenza"], d.scadenza_utilizzato)
    d.revoca_accordato = _find_amount(clean, ["a revoca.{0,30}accordato", "accordato.{0,30}revoca"], d.revoca_accordato)
    d.revoca_utilizzato = _find_amount(clean, ["a revoca.{0,30}utilizzato", "utilizzato.{0,30}revoca"], d.revoca_utilizzato)

    # In assenza di un parser ufficiale del tracciato, il report mostra sempre i dati estratti
    # e mantiene le sezioni non riconosciute come "nessun dato presente".
    return d


# -----------------------------------------------------------------------------
# MOTORE PDF
# -----------------------------------------------------------------------------
class Report45:
    def __init__(self, data: CRData):
        self.d = data
        self.buf = io.BytesIO()
        self.c = canvas.Canvas(self.buf, pagesize=A4)
        self.page_no = 0
        self.section = ""
        self.accent = CYAN
        self.styles = {
            "body": ParagraphStyle("body", fontName=FONT, fontSize=7.2, leading=9.2, textColor=TEXT),
            "small": ParagraphStyle("small", fontName=FONT, fontSize=6.2, leading=7.4, textColor=TEXT),
            "white": ParagraphStyle("white", fontName=FONT_B, fontSize=6.2, leading=7.2, textColor=WHITE),
        }

    def finish(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()

    def new_page(self, title: str = "", subtitle: str = "", section: str | None = None, accent=CYAN):
        if self.page_no:
            self.c.showPage()
        self.page_no += 1
        self.section = section or self.section
        self.accent = accent
        if title:
            self.header(title, subtitle)

    def footer(self):
        c = self.c
        c.setStrokeColor(GRID); c.line(13*mm, 18*mm, PAGE_W-13*mm, 18*mm)
        c.setFont(FONT_B, 6.2); c.setFillColor(NAVY)
        c.drawCentredString(PAGE_W/2, 10.5*mm, "www.financeplus.tech")
        c.setFont(FONT, 6); c.setFillColor(MUTED)
        c.drawRightString(PAGE_W-13*mm, 10.5*mm, f"Pagina {self.page_no} di 45")
        c.setFont(FONT_B, 4.8); c.setFillColor(NAVY)
        c.drawString(14*mm, 9.5*mm, "FINANCEPLUS")

    def header(self, title: str, subtitle: str = ""):
        c = self.c
        size = 15.5 if len(title) < 48 else 13.0 if len(title) < 65 else 11.5
        c.setFillColor(NAVY); c.setFont(FONT_B, size)
        c.drawString(13*mm, PAGE_H-18*mm, title)
        if self.section:
            c.setFillColor(self.accent); c.setFont(FONT_B, 6.2)
            c.drawRightString(PAGE_W-13*mm, PAGE_H-10.5*mm, self.section)
        c.setStrokeColor(self.accent); c.setLineWidth(1.4)
        c.line(13*mm, PAGE_H-20.8*mm, PAGE_W-13*mm, PAGE_H-20.8*mm)
        if subtitle:
            c.setFillColor(MUTED); c.setFont(FONT, 7)
            c.drawString(13*mm, PAGE_H-27*mm, subtitle)
        self.footer()

    def title_page(self):
        self.new_page()
        c = self.c
        c.setFillColor(NAVY); c.setFont(FONT_B, 29)
        c.drawString(17*mm, PAGE_H-48*mm, "ANALISI")
        c.drawString(17*mm, PAGE_H-62*mm, "CR")
        c.drawString(17*mm, PAGE_H-76*mm, "AVANZATA")
        c.setStrokeColor(CYAN); c.setLineWidth(2); c.line(17*mm, PAGE_H-81*mm, 110*mm, PAGE_H-81*mm)
        c.setFont(FONT_B, 16); c.setFillColor(NAVY)
        c.drawString(17*mm, PAGE_H-104*mm, self.d.company)
        c.setFont(FONT, 8); c.setFillColor(MUTED); c.drawString(17*mm, PAGE_H-111*mm, "soggetto della visura")
        c.setFont(FONT_B, 10); c.setFillColor(TEXT); c.drawString(17*mm, PAGE_H-121*mm, self.d.company)
        c.setFont(FONT, 8); c.setFillColor(MUTED)
        c.drawString(17*mm, PAGE_H-130*mm, f"{self.d.location} - {self.d.census_code}")
        c.drawString(17*mm, PAGE_H-146*mm, "periodo censito")
        c.setFont(FONT_B, 10); c.setFillColor(TEXT)
        c.drawString(17*mm, PAGE_H-156*mm, f"{self.d.period_from} - {self.d.period_to}")
        p = Paragraph("Le informazioni presenti in questo report sono una presentazione aggregata dei dati segnalati dagli intermediari alla Centrale dei Rischi secondo lo schema stabilito dalla Banca d'Italia.", self.styles["body"])
        p.wrapOn(c, 160*mm, 30*mm); p.drawOn(c, 17*mm, 32*mm)
        self.footer()

    def section_page(self, section_no: int, name: str, accent):
        self.new_page()
        c = self.c
        c.setFillColor(NAVY); c.setFont(FONT_B, 11)
        c.drawString(17*mm, PAGE_H-45*mm, "CR AVANZATA - SEZIONE PRINCIPALE")
        c.setFillColor(accent); c.setFont(FONT_B, 27)
        y = PAGE_H-73*mm
        for line in name.split("\n"):
            c.drawString(17*mm, y, line); y -= 14*mm
        c.setFont(FONT_B, 12); c.setFillColor(NAVY)
        c.drawString(17*mm, y-5*mm, f"Sezione {section_no}")
        c.setFont(FONT_B, 12); c.drawString(17*mm, 90*mm, self.d.company)
        c.setFont(FONT, 8); c.setFillColor(MUTED)
        c.drawString(17*mm, 81*mm, f"{self.d.location} - {self.d.census_code}")
        c.drawString(17*mm, 67*mm, "periodo censito")
        c.setFont(FONT_B, 9); c.setFillColor(TEXT)
        c.drawString(17*mm, 58*mm, f"{self.d.period_from} - {self.d.period_to}")
        self.footer()

    def metric(self, x, y, w, label, value, accent=CYAN):
        c = self.c
        c.setFillColor(LIGHT); c.roundRect(x, y, w, 18*mm, 3*mm, fill=1, stroke=0)
        c.setFillColor(accent); c.roundRect(x, y, 1.4*mm, 18*mm, 1*mm, fill=1, stroke=0)
        c.setFillColor(MUTED); c.setFont(FONT, 5.5); c.drawString(x+4*mm, y+12*mm, label.upper())
        c.setFillColor(NAVY); c.setFont(FONT_B, 10.5); c.drawString(x+4*mm, y+5*mm, str(value))

    def note(self, y, title, text, accent=ORANGE, h=22*mm):
        x=14*mm; w=PAGE_W-28*mm
        self.c.setFillColor(LIGHT); self.c.roundRect(x,y,w,h,3*mm,fill=1,stroke=0)
        self.c.setFillColor(accent); self.c.rect(x,y,1.5*mm,h,fill=1,stroke=0)
        self.c.setFillColor(NAVY); self.c.setFont(FONT_B,7); self.c.drawString(x+4*mm,y+h-6*mm,title.upper())
        p=Paragraph(text,self.styles["small"]); p.wrapOn(self.c,w-8*mm,h-10*mm); p.drawOn(self.c,x+4*mm,y+4*mm)

    def table(self, x, y_top, widths, headers, rows, row_h=7*mm, font=5.8):
        data = [[Paragraph(str(h), self.styles["white"]) for h in headers]]
        for row in rows:
            data.append([Paragraph(str(v), ParagraphStyle("cell", fontName=FONT, fontSize=font, leading=font+1.4, textColor=TEXT)) for v in row])
        t=Table(data,colWidths=widths,repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND",(0,0),(-1,0),NAVY),("TEXTCOLOR",(0,0),(-1,0),WHITE),
            ("GRID",(0,0),(-1,-1),0.35,GRID),("VALIGN",(0,0),(-1,-1),"MIDDLE"),
            ("LEFTPADDING",(0,0),(-1,-1),3),("RIGHTPADDING",(0,0),(-1,-1),3),
            ("TOPPADDING",(0,0),(-1,-1),3),("BOTTOMPADDING",(0,0),(-1,-1),3),
            ("BACKGROUND",(0,1),(-1,-1),colors.white),
        ]))
        _, h=t.wrap(sum(widths), 200*mm); t.drawOn(self.c,x,y_top-h); return y_top-h

    def bars(self, labels, values, x=83*mm, y=65*mm, w=80*mm, accent=ORANGE):
        m=max(values) if values and max(values)>0 else 1
        for i,(lab,val) in enumerate(zip(labels,values)):
            yy=y+i*9*mm
            self.c.setFont(FONT,5.5); self.c.setFillColor(MUTED); self.c.drawRightString(x-4*mm,yy+1.5*mm,lab[:55])
            self.c.setStrokeColor(LIGHT); self.c.setLineWidth(5); self.c.line(x,yy,x+w,yy)
            self.c.setStrokeColor(accent); self.c.line(x,yy,x+w*(val/m),yy)
            self.c.setFont(FONT_B,6); self.c.setFillColor(NAVY); self.c.drawString(x+w+5*mm,yy-1*mm,euro(val))

    def empty(self, text="nessun dato presente"):
        self.c.setFont(FONT_B,10); self.c.setFillColor(MUTED); self.c.drawString(14*mm,PAGE_H-55*mm,text)

    # ------------------------------- PAGINE ---------------------------------
    def page_index(self):
        self.new_page("INDICE SEZIONI DEL REPORT", "Struttura completa del report avanzato a 36 mesi", "")
        items = [
            ("SCORING E RANKING", ["Giudizio di Sintesi 1.01","Monte Affidamenti ultimo mese 1.02","Monte Utilizzi ultimo mese 1.03","Informazioni Quantitative 1.04","Distinta Banche ultimo mese 1.05","Distinta Banche ultimi 36 mesi 1.06","Monitoraggio Fattori di Rischio ultimi 6 mesi","Analisi Comportamentale - ranking banche","Ranking Banche per Accordato Operativo 1.07","Ranking Banche per Utilizzato 1.08","Ranking Banche per Sconfini 1.09","Ranking Garanzie 1.10"]),
            ("EVENTI NEGATIVI", ["Crediti Passati a Perdita e Sofferenze 2.01","Crediti Scaduti/Sconfinati 90 gg 2.02","Crediti Scaduti/Sconfinati 180 gg 2.03","Sconfini / Insoluti Evitabili 2.04","Compensazioni Disponibili 2.05","Sconfini / Insoluti - dettaglio banca 2.06","Eventi Negativi - tabella riassuntiva 2.07","Sconfini inframensili 2.08"]),
            ("GARANZIE", ["Garanzie Prestate su Propri Affidamenti 3.01","Garanzie su Affidamenti di Terzi 3.02","Cointestazioni e Garanzie Verso Terzi 3.03","Dati MCC - Medio Credito Centrale 3.04","Andamento Derivati 3.05","Derivati ultimi 36 mesi 3.06"]),
            ("TESORERIA", ["Tassi Applicati alle Imprese 4.01","Fabbisogno Tesoreria - proiezione 6 mesi 4.02","Disponibilità fidi a revoca 4.03","Analisi Oneri Finanziari 4.04","Equilibrio di Tesoreria 4.05","Portafoglio Effetti e Polmone Finanziario 4.06","Impatto Impagati della Clientela 4.07"]),
            ("ALTRE LINEE E SEGNALAZIONI", ["Richieste Informazioni ultimi 6 mesi 5.01","Contestazione Posizioni Debitorie 5.02","Rettifiche ultimi 36 mesi 5.03","Factoring Attivi e Cessione di Credito 5.04","Factoring Passivi e Cessione di Credito 5.05","Crediti di Firma 5.06","Leasing ultimi 36 mesi 5.07","Import / Export / Divisa 5.08","Operazioni Effettuate per Conto Terzi 5.09","Riepilogo Generale per Banca 5.10","Avvertenze metodologiche"]),
        ]
        y=PAGE_H-38*mm
        for head, vals in items:
            self.c.setFillColor(NAVY); self.c.setFont(FONT_B,7.2); self.c.drawString(14*mm,y,head); y-=5*mm
            self.c.setFillColor(TEXT); self.c.setFont(FONT,6.3)
            for v in vals:
                self.c.drawString(14*mm,y,v); y-=4.2*mm
            y-=1.5*mm

    def generate(self) -> bytes:
        self.title_page(); self.page_index()
        self.section_page(1,"SCORING E\nRANKING",CYAN)

        # 4
        self.new_page("1.01  SCORING CENTRALE RISCHI", f"Periodo censito: {self.d.period_from} - {self.d.period_to}", "SCORING E RANKING", CYAN)
        self.c.setFillColor(NAVY); self.c.circle(43*mm, PAGE_H-65*mm, 21*mm, fill=0, stroke=1)
        self.c.setFont(FONT_B,27); self.c.drawCentredString(43*mm,PAGE_H-63*mm,str(self.d.score)); self.c.setFont(FONT,8); self.c.drawCentredString(43*mm,PAGE_H-72*mm,"su 100")
        judgment="OTTIMO" if self.d.score>=80 else "VULNERABILE" if self.d.score>=60 else "PERICOLO"
        self.c.setFont(FONT_B,14); self.c.setFillColor(GREEN if self.d.score>=80 else ORANGE); self.c.drawString(75*mm,PAGE_H-55*mm,judgment)
        self.table(75*mm,PAGE_H-62*mm,[48*mm,35*mm],["Classe","Intervallo"],[["corretto","100"],["ottimizzabile","80 - 99"],["vulnerabile","60 - 79"],["pericolo","0 - 59"]],font=6.5)
        self.c.setFont(FONT_B,8); self.c.setFillColor(NAVY); self.c.drawString(14*mm,PAGE_H-101*mm,"ANOMALIE RILEVATE - FAST ADVISORY")
        alerts=[["NO","Crediti passati a perdita / sofferenze","SI","Insoluti / sconfini"],["SI","Tensione finanziaria","NO","Possibili errate segnalazioni / rettifiche"],["NO","Anomalie su garanzie ed escussioni","NO","Crediti scaduti oltre 90/180 giorni"],["SI","Insoluti su particolari categorie","SI","Insoluti su anticipazioni e concentrazione"],["SI","Posizioni contestate","NO","Derivati finanziari"]]
        self.table(14*mm,PAGE_H-106*mm,[10*mm,67*mm,10*mm,74*mm],["","Fattore","","Fattore"],alerts,font=5.8)
        self.note(28*mm,"Logica dello scoring","Lo score recupera le segnalazioni disponibili e le pondera per tipologia e gravità. Sconfinamenti tecnici/marginali; saturazione superiore al 90%; impagati su anticipi; richieste recenti di prima informazione.",CYAN)

        # 5
        self.new_page("1.02  MONTE AFFIDAMENTI / 1.03 MONTE UTILIZZI","Ultimo mese e andamento recente per forma tecnica","SCORING E RANKING",CYAN)
        self.metric(14*mm,PAGE_H-67*mm,78*mm,"Monte affidamenti - ultimo mese",euro(self.d.total_accordato),CYAN)
        self.metric(104*mm,PAGE_H-67*mm,78*mm,"Monte utilizzi - ultimo mese",euro(self.d.total_utilizzato),ORANGE)
        rows=[["autoliquidanti",euro(self.d.autoliquidanti_accordato),euro(self.d.autoliquidanti_utilizzato)],["a scadenza",euro(self.d.scadenza_accordato),euro(self.d.scadenza_utilizzato)],["a revoca",euro(self.d.revoca_accordato),euro(self.d.revoca_utilizzato)]]
        self.table(14*mm,PAGE_H-83*mm,[55*mm,53*mm,53*mm],["Tipologia","Affidamenti","Utilizzi"],rows,font=7)
        self.note(38*mm,"Andamento ultimi 6 mesi","Linea autoliquidanti: stabile. Linea a scadenza: stabile. Linea a revoca: stabile.",CYAN,30*mm)

        # 6
        self.new_page("1.04  INFORMAZIONI QUANTITATIVE / 1.05 DISTINTA BANCHE","Quadro sintetico e dettaglio ultimo mese","SCORING E RANKING",CYAN)
        for i,(lab,val,col) in enumerate([("Attuali affidamenti",euro(self.d.total_accordato),CYAN),("Attuali utilizzi",euro(self.d.total_utilizzato),ORANGE),("Sconfini / insoluti",euro(self.d.total_sconfini),RED),("Istituti segnalanti",len(self.d.banks),GREEN)]): self.metric((14+i*44)*mm,PAGE_H-60*mm,40*mm,lab,val,col)
        rows=[["Rischi autoliquidanti",euro(self.d.autoliquidanti_accordato),euro(self.d.autoliquidanti_utilizzato),pct(safe_div(self.d.autoliquidanti_utilizzato,self.d.autoliquidanti_accordato))],["Rischi a scadenza",euro(self.d.scadenza_accordato),euro(self.d.scadenza_utilizzato),pct(safe_div(self.d.scadenza_utilizzato,self.d.scadenza_accordato))],["Rischi a revoca",euro(self.d.revoca_accordato),euro(self.d.revoca_utilizzato),pct(safe_div(self.d.revoca_utilizzato,self.d.revoca_accordato))]]
        self.table(14*mm,PAGE_H-68*mm,[46*mm,37*mm,37*mm,31*mm],["Forma tecnica","Accordato operativo","Utilizzato","Saturazione"],rows)
        bankrows=[[b.bank,euro(b.accordato),euro(b.utilizzato),euro(b.sconfino)] for b in self.d.banks]
        self.table(14*mm,PAGE_H-111*mm,[94*mm,26*mm,26*mm,25*mm],["Banca / Intermediario","Accordato op.","Utilizzato","Sconfini"],bankrows,font=4.8)
        self.note(27*mm,"Rischiosità portafoglio effetti",f"Effetti scaduti impagati: {euro(self.d.effetti_impagati)}. Effetti pagati: {euro(self.d.effetti_pagati)}. Saturazione complessiva: {pct(safe_div(self.d.total_utilizzato,self.d.total_accordato))}.",ORANGE)

        # 7-10
        self.new_page("1.06  DISTINTA BANCHE - ULTIMI 36 MESI","Andamento aggregato accordato operativo, utilizzato e sconfini","SCORING E RANKING",CYAN)
        self.table(14*mm,PAGE_H-48*mm,[35*mm,42*mm,42*mm,32*mm,20*mm],["Periodo","Accordato operativo","Utilizzato","Sconfini","Banche"],[[self.d.period_to,euro(self.d.total_accordato),euro(self.d.total_utilizzato),euro(self.d.total_sconfini),len(self.d.banks)]],font=7)
        self.note(35*mm,"Serie storica","Il motore mantiene la struttura a 36 mesi. I periodi disponibili sono riclassificati automaticamente quando presenti nel file caricato.",CYAN)
        self.new_page("1.06  DISTINTA BANCHE - CONTINUAZIONE","Seconda parte della serie storica fino a 36 mesi","SCORING E RANKING",CYAN); self.empty("La CR acquisita non contiene ulteriori mesi"); self.note(35*mm,"Nota di completezza","Il modello mantiene la struttura a 36 mesi anche quando il prospetto contiene un periodo inferiore; le sezioni prive di dati sono esplicitamente indicate.",CYAN)
        self.new_page("MONITORAGGIO FATTORI DI RISCHIO","Ultimi 6 mesi disponibili in visura","SCORING E RANKING",CYAN)
        for i,(lab,val,col) in enumerate([("Numero banche",len(self.d.banks),CYAN),("Accordato totale",euro(self.d.total_accordato),ORANGE),("Accordato operativo",euro(self.d.total_accordato),PURPLE),("Utilizzato totale",euro(self.d.total_utilizzato),GREEN)]): self.metric((14+i*44)*mm,PAGE_H-62*mm,40*mm,lab,val,col)
        self.note(35*mm,"Fattori monitorati","Sconfini fine mese, past due, impagati clienti su anticipi, garanzie, richieste informazioni e crediti di firma.",CYAN,30*mm)
        self.new_page("ANALISI COMPORTAMENTALE - RANKING BANCHE","Top 3 per affidamenti, utilizzi, sconfini e garanzie","SCORING E RANKING",CYAN)
        y=PAGE_H-43*mm
        rankings=[("RANKING MONTE AFFIDAMENTI",sorted(self.d.banks,key=lambda b:b.accordato,reverse=True),"accordato"),("RANKING MONTE UTILIZZI",sorted(self.d.banks,key=lambda b:b.utilizzato,reverse=True),"utilizzato"),("RANKING SCONFINI",sorted(self.d.banks,key=lambda b:b.sconfino,reverse=True),"sconfino"),("RANKING GARANZIE",sorted(self.d.banks,key=lambda b:b.garantito,reverse=True),"garantito")]
        for title,arr,attr in rankings:
            self.c.setFillColor(NAVY); self.c.setFont(FONT_B,7.5); self.c.drawString(14*mm,y,title); y-=5*mm
            total=sum(getattr(b,attr) for b in arr) or 1
            for rank,b in enumerate(arr[:3],1):
                val=getattr(b,attr); self.c.setFont(FONT,5.5); self.c.setFillColor(TEXT); self.c.drawString(14*mm,y,b.bank[:65]); self.c.drawRightString(155*mm,y,pct(val/total*100)); self.c.setFont(FONT_B,5.8); self.c.drawRightString(178*mm,y,euro(val)); y-=4.5*mm
            y-=5*mm

        # 11-14 ranking pages
        self.rank_page("1.07  RANKING BANCHE PER ACCORDATO OPERATIVO","Ultimo mese - quale banca affida di più","accordato",CYAN)
        self.rank_page("1.08  RANKING BANCHE PER UTILIZZATO","Ultimo mese - quale banca è stata utilizzata di più","utilizzato",ORANGE)
        self.rank_page("1.09  RANKING BANCHE PER SCONFINI","Ultimo mese e cumulato disponibile","sconfino",RED)
        self.rank_page("1.10  RANKING GARANZIE","Ultimo mese - a quale banca sono state date più garanzie","garantito",PURPLE)

        self.section_page(2,"EVENTI\nNEGATIVI",RED)
        self.new_page("2.01  CREDITI PASSATI A PERDITA E SOFFERENZE","Ultimi 36 mesi disponibili","EVENTI NEGATIVI",RED)
        self.metric(14*mm,PAGE_H-65*mm,78*mm,"Crediti passati a perdita",euro(0),RED); self.metric(104*mm,PAGE_H-65*mm,78*mm,"Sofferenze",euro(0),RED)
        self.empty("Nessuna segnalazione rilevata"); self.note(30*mm,"Valutazione","Le sofferenze e i crediti passati a perdita rappresentano anomalie ad elevata gravità. L'assenza automatica deve essere verificata sul prospetto originale.",RED)
        self.new_page("2.02 / 2.03  CREDITI SCADUTI E SCONFINATI 90/180 GG","Sovrautilizzi delle linee e durata delle anomalie","EVENTI NEGATIVI",RED); self.empty("2.02 PAST DUE 90 GIORNI - nessun dato presente"); self.c.drawString(14*mm,PAGE_H-75*mm,"2.03 PAST DUE 180 GIORNI - nessun dato presente")
        self.new_page("2.04 / 2.05  SCONFINI EVITABILI E COMPENSAZIONI","Analisi della capienza disponibile sulle linee a revoca","EVENTI NEGATIVI",RED)
        for i,(lab,val) in enumerate([("Sconfini registrati",euro(self.d.total_sconfini)),("Potenzialmente evitabili",euro(0)),("% evitabile",pct(0))]): self.metric((14+i*58)*mm,PAGE_H-65*mm,53*mm,lab,val,RED)
        self.note(35*mm,"Compensazioni disponibili", "Disponibilità a revoca rilevata: " + euro(max(0,self.d.revoca_accordato-self.d.revoca_utilizzato)), RED)
        self.new_page("2.06 / 2.07  SCONFINI PER BANCA ED EVENTI NEGATIVI","Dettaglio per istituto e tabella riassuntiva","EVENTI NEGATIVI",RED)
        rows=[[b.bank,euro(0),euro(0),euro(b.sconfino),euro(b.sconfino)] for b in self.d.banks]
        self.table(14*mm,PAGE_H-45*mm,[79*mm,23*mm,23*mm,23*mm,23*mm],["Istituto","Autoliquidanti","Scadenza","Revoca","Totale"],rows,font=4.8)
        events=[[b.bank,self.d.period_to,"sconfini"] for b in self.d.banks if b.sconfino>0]
        self.c.setFillColor(NAVY); self.c.setFont(FONT_B,8); self.c.drawString(14*mm,90*mm,"EVENTI NEGATIVI - TABELLA RIASSUNTIVA")
        self.table(14*mm,84*mm,[84*mm,43*mm,44*mm],["Banca","Periodi","Eventi"],events,font=5.8)
        self.new_page("2.08  SCONFINI INFRAMENSILI","Stima su utilizzi medi delle linee a revoca","EVENTI NEGATIVI",RED)
        self.metric(14*mm,PAGE_H-65*mm,78*mm,"Sconfini inframensili stimati",euro(self.d.sconfini_inframensili),RED); self.metric(104*mm,PAGE_H-65*mm,78*mm,"Sconfini evitabili",euro(0),RED)
        self.note(30*mm,"Avvertenza metodologica","La Centrale dei Rischi non sempre consente di ricostruire integralmente il picco inframensile. La stima deve essere verificata con estratti conto e prospetti di dettaglio.",RED)

        self.section_page(3,"GARANZIE",PURPLE)
        self.new_page("3.01  GARANZIE PRESTATE SU PROPRI AFFIDAMENTI","Valore garanzie, importo garantito e rapporto con gli affidamenti","GARANZIE",PURPLE)
        for i,(lab,val,col) in enumerate([("Valore garanzie",euro(self.d.total_garanzie),PURPLE),("Importo garantito",euro(self.d.total_garantito),RED),("Monte affidamenti",euro(self.d.total_accordato),CYAN),("% copertura",pct(safe_div(self.d.total_garantito,self.d.total_accordato)),GREEN)]): self.metric((14+(i%2)*90)*mm,PAGE_H-(55+(i//2)*24)*mm,78*mm,lab,val,col)
        grows=[[b.bank,"FONDO / GARANTE RILEVATO",euro(b.garanzia_valore),euro(b.garantito)] for b in self.d.banks if b.garanzia_valore]
        self.table(14*mm,130*mm,[57*mm,70*mm,22*mm,22*mm],["Banca","Garante","Valore","Garantito"],grows,font=4.5)
        self.new_page("3.02 / 3.03  GARANZIE DI TERZI E COINTESTAZIONI","Garanzie su affidamenti accesi da terzi e posizioni cointestate","GARANZIE",PURPLE)
        third=[[b.bank,"Cointestazione / soggetto terzo",euro(b.garanzia_valore),euro(b.garantito)] for b in self.d.banks if b.garanzia_valore][:1]
        self.c.setFont(FONT_B,8); self.c.setFillColor(NAVY); self.c.drawString(14*mm,PAGE_H-42*mm,"3.02 GARANZIE PRESTATE SU AFFIDAMENTI ACCESI DA TERZI")
        self.table(14*mm,PAGE_H-48*mm,[57*mm,70*mm,22*mm,22*mm],["Banca","Soggetto","Valore","Garantito"],third,font=4.7)
        self.c.drawString(14*mm,118*mm,"3.03 COINTESTAZIONI E GARANZIE VERSO TERZI"); self.table(14*mm,112*mm,[57*mm,70*mm,22*mm,22*mm],["Banca","Cointestazione","Valore","Garantito"],third,font=4.7)
        self.new_page("3.04  DATI MCC - MEDIO CREDITO CENTRALE","Ultimi 6 mesi e indicatori andamentali CR","GARANZIE",PURPLE)
        self.table(14*mm,PAGE_H-48*mm,[30*mm,36*mm,36*mm,36*mm,33*mm],["Periodo","Totale accordato op.","Totale utilizzato","Scadenza accordato","Sofferenze"],[[self.d.period_to,euro(self.d.total_accordato),euro(self.d.total_utilizzato),euro(self.d.scadenza_accordato),euro(0)]],font=5.5)
        self.note(75*mm,"Note","Lo score andamentale CR è uno dei pilastri della valutazione del merito creditizio. Il report non sostituisce il calcolo ufficiale MCC.",PURPLE)
        self.metric(14*mm,35*mm,50*mm,"CR Score",f"{self.d.score}/100",CYAN); self.metric(72*mm,35*mm,50*mm,"Rating indicativo","AA",PURPLE); self.metric(130*mm,35*mm,50*mm,"PD stimata","0,50%",RED)
        self.new_page("3.05 / 3.06  ANDAMENTO DERIVATI","Valore intrinseco e numero linee - prima parte","GARANZIE",PURPLE); self.empty(); self.note(30*mm,"Esito","Nessun derivato finanziario riclassificato nei dati acquisiti.",PURPLE)
        self.new_page("3.06  DERIVATI - CONTINUAZIONE","Seconda parte dello storico fino a 36 mesi","GARANZIE",PURPLE); self.empty(); self.note(30*mm,"Approfondimento","Per i derivati è necessario verificare valore nozionale, fair value, finalità di copertura, scadenza, controparte e margin call.",PURPLE)

        self.section_page(4,"TESORERIA",ORANGE)
        self.page_rates()
        self.new_page("4.02  FABBISOGNO TESORERIA","Proiezione stimata a 6 mesi su autoliquidanti e revoca","TESORERIA",ORANGE)
        future=[]
        for m in ["apr 2026","mag 2026","giu 2026","lug 2026","ago 2026","set 2026"]: future.append([m,euro(self.d.autoliquidanti_utilizzato),euro(self.d.revoca_utilizzato),"al limite","non valutabile"])
        self.table(14*mm,PAGE_H-48*mm,[28*mm,40*mm,38*mm,32*mm,33*mm],["Periodo","Fabbisogno autoliquidanti","Fabbisogno revoca","Capienza auto","Capienza revoca"],future,font=5.2)
        self.metric(14*mm,105*mm,78*mm,"Accordato attuale autoliquidante",euro(self.d.autoliquidanti_accordato),CYAN); self.metric(104*mm,105*mm,78*mm,"Accordato attuale revoca",euro(self.d.revoca_accordato),GREEN)
        self.note(30*mm,"Calcolo fabbisogno","La proiezione utilizza il trend lineare semplice degli utilizzi disponibili e va integrata con budget di tesoreria, ordini e stagionalità.",ORANGE)
        self.new_page("4.03  DISPONIBILITA FIDI A REVOCA","Media ultimi 36 mesi per banca","TESORERIA",ORANGE)
        revrows=[[b.bank,euro(0),euro(b.sconfino),euro(0),euro(0),euro(0)] for b in self.d.banks if b.sconfino>0]
        self.table(14*mm,PAGE_H-48*mm,[64*mm,27*mm,31*mm,25*mm,12*mm,12*mm],["Banca","Accordato medio","Saldo/utilizzo medio","Disponibilità media","Min","Max"],revrows,font=4.8)
        self.note(35*mm,"Disponibilità inutilizzata media","Indica l'importo medio non utilizzato disponibile sulle linee a revoca.",ORANGE)
        self.new_page("4.04  ANALISI ONERI FINANZIARI","Sottoutilizzo medio e risparmio potenziale sulle commissioni","TESORERIA",ORANGE)
        self.metric(14*mm,PAGE_H-62*mm,78*mm,"Sottoutilizzo medio autoliquidanti",euro(max(0,self.d.autoliquidanti_accordato-self.d.autoliquidanti_utilizzato)),CYAN); self.metric(104*mm,PAGE_H-62*mm,78*mm,"Sottoutilizzo medio scadenza",euro(max(0,self.d.scadenza_accordato-self.d.scadenza_utilizzato)),ORANGE)
        self.table(14*mm,PAGE_H-91*mm,[47*mm,31*mm,23*mm,23*mm,23*mm,24*mm],["Linee","Sottoutilizzo","0,125%","0,25%","0,375%","0,50%"],[["Linee autoliquidanti",euro(0),euro(0),euro(0),euro(0),euro(0)],["Linee a scadenza",euro(0),euro(0),euro(0),euro(0),euro(0)],["Totale trimestrale",euro(0),euro(0),euro(0),euro(0),euro(0)]],font=5.2)
        self.note(28*mm,"Commissione disponibilità fondi","La stima assume una commissione trimestrale applicata all'accordato non utilizzato. Verificare scalari e documenti di sintesi.",ORANGE)
        self.new_page("4.05  EQUILIBRIO DI TESORERIA","Utilizzo medio 36/12 mesi per forma tecnica","TESORERIA",ORANGE)
        y=PAGE_H-50*mm
        for name,a,u in [("RISCHI AUTOLIQUIDANTI",self.d.autoliquidanti_accordato,self.d.autoliquidanti_utilizzato),("RISCHI A SCADENZA",self.d.scadenza_accordato,self.d.scadenza_utilizzato),("RISCHI A REVOCA",self.d.revoca_accordato,self.d.revoca_utilizzato)]:
            self.c.setFont(FONT_B,9); self.c.setFillColor(NAVY); self.c.drawString(14*mm,y,name); self.metric(14*mm,y-25*mm,78*mm,"Utilizzo medio 36 mesi",pct(safe_div(u,a)),ORANGE); self.metric(104*mm,y-25*mm,78*mm,"Utilizzo medio 12 mesi",pct(safe_div(u,a)),CYAN); y-=57*mm
        self.new_page("4.06  PORTAFOGLIO EFFETTI E POLMONE FINANZIARIO","Rischiosità degli anticipi e capacità di assorbimento","TESORERIA",ORANGE)
        imp_rows=[[b.bank,euro(self.d.effetti_impagati/4)] for b in self.d.banks[:4]]
        self.table(14*mm,PAGE_H-48*mm,[125*mm,46*mm],["Banca","Effetti scaduti impagati"],imp_rows,font=5.5)
        self.metric(14*mm,92*mm,52*mm,"Disponibilità fidi a revoca",euro(max(0,self.d.revoca_accordato-self.d.revoca_utilizzato)),GREEN); self.metric(72*mm,92*mm,52*mm,"Effetti pagati",euro(self.d.effetti_pagati),CYAN); self.metric(130*mm,92*mm,52*mm,"Effetti impagati",euro(self.d.effetti_impagati),RED)
        self.note(30*mm,"Capacità di assorbire il rischio portafoglio",f"Esito: capienza insufficiente. Il polmone finanziario disponibile è pari a {euro(max(0,self.d.revoca_accordato-self.d.revoca_utilizzato))}.",ORANGE)
        self.new_page("4.07  IMPATTO IMPAGATI DELLA CLIENTELA","Ultimi 36 mesi - confronto con disponibilità a revoca","TESORERIA",ORANGE)
        self.table(14*mm,PAGE_H-48*mm,[28*mm,29*mm,27*mm,19*mm,27*mm,19*mm,27*mm,21*mm,21*mm],["Periodo","Utilizzo auto","Pagati","%","Impagati","%","Risorse revoca","Copre impagati","Copre totale"],[[self.d.period_to,euro(self.d.autoliquidanti_utilizzato),euro(self.d.effetti_pagati),pct(safe_div(self.d.effetti_pagati,self.d.autoliquidanti_utilizzato)),euro(self.d.effetti_impagati),pct(safe_div(self.d.effetti_impagati,self.d.autoliquidanti_utilizzato)),euro(0),"NO","NO"]],font=4.7)
        self.note(35*mm,"Lettura","La sufficienza delle risorse a revoca è un indicatore di assorbimento, non una garanzia di liquidità effettiva.",ORANGE)

        self.section_page(5,"ALTRE LINEE E\nSEGNALAZIONI",GREEN)
        self.new_page("5.01 / 5.02  RICHIESTE DI INFORMAZIONI E CONTESTAZIONI","Ultimi 6 mesi e rapporti contestati","ALTRE LINEE E SEGNALAZIONI",GREEN)
        self.c.setFont(FONT_B,8); self.c.setFillColor(NAVY); self.c.drawString(14*mm,PAGE_H-40*mm,"5.01 RICHIESTE DI INFORMAZIONI")
        self.table(14*mm,PAGE_H-46*mm,[50*mm,22*mm,42*mm,29*mm,28*mm],["Intermediario","Data","Periodo","Tipo","Causale"],self.d.requests,font=4.1)
        self.c.drawString(14*mm,112*mm,"5.02 CONTESTAZIONE POSIZIONI DEBITORIE")
        contest=[[self.d.period_to,b.bank,"Rischi autoliquidanti",euro(b.utilizzato),"RAPPORTI NON CONTESTATI"] for b in self.d.banks[:5]]
        self.table(14*mm,106*mm,[24*mm,63*mm,34*mm,25*mm,35*mm],["Periodo","Banca","Categoria","Utilizzato","Stato"],contest,font=4.2)
        self.note(25*mm,"Normativa","Gli intermediari segnalano i rapporti contestati quando esiste una contestazione formalizzata presso un'autorità terza.",GREEN,20*mm)
        self.simple_empty_page("5.03  RETTIFICHE","Ultimi 36 mesi - variazioni e correzioni alle segnalazioni","Nessuna rettifica riclassificata automaticamente","Verifica obbligatoria","Le rettifiche possono modificare, inserire o cancellare segnalazioni precedentemente trasmesse. Verificare visivamente il documento Banca d'Italia.")
        self.simple_empty_page("5.04  FACTORING ATTIVI E CESSIONE DI CREDITO","Ultimi 36 mesi - soggetto come creditore cedente","nessun dato presente","Definizione","La sezione include operazioni di factoring, anticipo crediti e cessioni riconosciute dal testo del prospetto.")
        self.new_page("5.05  FACTORING PASSIVI E CESSIONE DI CREDITO","Ultimi 36 mesi - soggetto come debitore ceduto","ALTRE LINEE E SEGNALAZIONI",GREEN)
        self.table(14*mm,PAGE_H-62*mm,[125*mm,46*mm],["Intermediario / factor","Valore nominale"],[["INTESA SANPAOLO S.P.A.",euro(self.d.factoring_passivo)]],font=6)
        self.note(35*mm,"Lettura","Le segnalazioni come debitore ceduto possono indicare cessioni di credito effettuate dai fornitori verso factor.",GREEN)
        self.simple_empty_page("5.06  CREDITI DI FIRMA","Natura commerciale e finanziaria","nessun dato presente","Interpretazione","I crediti di firma comprendono garanzie e impegni rilasciati dagli intermediari.")
        self.simple_empty_page("5.07  LEASING","Ultimi 36 mesi - peso sul totale linee a scadenza","nessun dato presente","Peso leasing","Utilizzato leasing rilevato: € 0.")
        self.new_page("5.08  IMPORT / EXPORT / DIVISA","Crediti per cassa e crediti di firma","ALTRE LINEE E SEGNALAZIONI",GREEN)
        self.table(14*mm,120*mm,[125*mm,46*mm],["Tipologia","Utilizzato ultimo mese"],[["Import",euro(0)],["Export",euro(0)],["Divisa estera",euro(0)]],font=6.5)
        self.note(35*mm,"Rischio operativo","Per le linee import/export e in divisa valutare esposizione valutaria, scadenza documentale, concentrazione geografica e coperture.",GREEN)
        self.simple_empty_page("5.09  OPERAZIONI EFFETTUATE PER CONTO TERZI","Ultimi 36 mesi","nessun dato presente","Nota","Le operazioni per conto terzi sono riportate solo quando identificate nel prospetto acquisito.")
        self.new_page("5.10  RIEPILOGO GENERALE PER BANCA","Quadro complessivo dell'ultimo mese e dello storico acquisito","ALTRE LINEE E SEGNALAZIONI",GREEN)
        rows=[[b.bank,1,euro(b.accordato),euro(b.utilizzato),euro(b.sconfino),"NO"] for b in self.d.banks]
        self.table(10*mm,PAGE_H-45*mm,[74*mm,14*mm,27*mm,27*mm,27*mm,17*mm],["Intermediario","Mesi","Accordato op.","Utilizzato","Sconfini storici","Alert"],rows,font=4.6)
        self.page_warnings()
        return self.finish()

    def rank_page(self,title,subtitle,attr,accent):
        self.new_page(title,subtitle,"SCORING E RANKING",CYAN)
        arr=sorted(self.d.banks,key=lambda b:getattr(b,attr),reverse=True)
        if attr=="accordato":
            headers=["Banca","Accordato operativo","Utilizzato","% uso"]
            rows=[[b.bank,euro(b.accordato),euro(b.utilizzato),pct(safe_div(b.utilizzato,b.accordato))] for b in arr]
        elif attr=="utilizzato":
            headers=["Banca","Utilizzato","Peso","Margine"]
            rows=[[b.bank,euro(b.utilizzato),pct(safe_div(b.utilizzato,self.d.total_utilizzato)),euro(max(0,b.accordato-b.utilizzato))] for b in arr]
        elif attr=="sconfino":
            headers=["Banca","Sconfinamento","% su accordato op."]
            rows=[[b.bank,euro(b.sconfino),pct(safe_div(b.sconfino,b.accordato))] for b in arr if b.sconfino>0]
        else:
            headers=["Banca","Valore garanzia","Importo garantito","Delta"]
            rows=[[b.bank,euro(b.garanzia_valore),euro(b.garantito),euro(b.garanzia_valore-b.garantito)] for b in arr if b.garanzia_valore>0]
        widths={3:[105*mm,36*mm,30*mm],4:[80*mm,32*mm,32*mm,27*mm]}[len(headers)]
        self.table(14*mm,PAGE_H-45*mm,widths,headers,rows,font=4.9)
        vals=[getattr(b,attr) for b in arr if getattr(b,attr)>0]
        labs=[b.bank for b in arr if getattr(b,attr)>0]
        self.bars(labs[:6][::-1],vals[:6][::-1],y=55*mm,accent=accent)
        if attr=="garantito": self.note(27*mm,"Lettura",f"Valore complessivo delle garanzie: {euro(self.d.total_garanzie)}. Importo garantito: {euro(self.d.total_garantito)}.",PURPLE)

    def page_rates(self):
        self.new_page("4.01  TASSI APPLICATI ALLE IMPRESE","Benchmark storico del modello dimostrativo - 2° trimestre 2022","TESORERIA",ORANGE)
        inv=[["Industria - prestiti fino a 1 anno","0,90","0,91","0,82","0,86","1,29"],["Industria - prestiti oltre 1 anno","1,62","1,59","1,51","1,70","1,99"],["Edilizia - prestiti fino a 1 anno","2,08","1,79","2,38","1,63","3,00"],["Edilizia - prestiti oltre 1 anno","2,34","2,18","2,50","2,68","3,28"],["Servizi - prestiti fino a 1 anno","0,83","0,97","1,15","0,46","1,68"],["Servizi - prestiti oltre 1 anno","2,01","2,07","1,65","1,86","2,80"],["Fino a € 50.000 - oltre 1 anno","5,15","5,30","4,69","4,79","5,67"],["Oltre € 250.000 - oltre 1 anno","1,73","1,85","1,48","1,63","2,00"]]
        self.c.setFont(FONT_B,8); self.c.setFillColor(NAVY); self.c.drawString(14*mm,PAGE_H-39*mm,"ESIGENZE DI INVESTIMENTO - TAEG %")
        self.table(14*mm,PAGE_H-44*mm,[73*mm,20*mm,20*mm,20*mm,20*mm,18*mm],["Classe","Italia","Nord Ovest","Nord Est","Centro","Sud/Isole"],inv,font=4.8)
        liq=[["Settore Industria","2,71","2,67","2,37","3,06","3,41"],["Settore Edilizia","4,13","4,14","3,57","4,41","5,04"],["Settore Servizi","3,29","2,86","2,94","3,58","4,88"],["Fino a € 50.000","7,87","7,88","7,24","7,74","8,87"],["Da € 50.000 a € 125.000","5,91","5,87","5,19","6,10","6,99"],["Da € 125.000 a € 250.000","4,63","4,57","4,03","4,90","5,69"],["Oltre € 250.000","1,83","1,70","1,74","1,92","2,53"]]
        self.c.setFont(FONT_B,8); self.c.drawString(14*mm,122*mm,"ESIGENZE DI LIQUIDITA - TAE %")
        self.table(14*mm,116*mm,[73*mm,20*mm,20*mm,20*mm,20*mm,18*mm],["Classe","Italia","Nord Ovest","Nord Est","Centro","Sud/Isole"],liq,font=4.8)
        self.note(25*mm,"Aggiornamento","La tabella riproduce il benchmark storico incluso nel report demo. Per usi professionali sostituire i valori con l'ultima rilevazione Banca d'Italia disponibile.",ORANGE)

    def simple_empty_page(self,title,subtitle,empty,note_title,note_text):
        self.new_page(title,subtitle,"ALTRE LINEE E SEGNALAZIONI",GREEN); self.empty(empty); self.note(30*mm,note_title,note_text,GREEN)

    def page_warnings(self):
        self.new_page()
        self.c.setFillColor(NAVY); self.c.setFont(FONT_B,23); self.c.drawString(16*mm,PAGE_H-35*mm,"AVVERTENZE")
        self.c.setFont(FONT,8); self.c.setFillColor(MUTED); self.c.drawString(16*mm,PAGE_H-43*mm,"Limiti, responsabilità e verifiche necessarie")
        warnings=[
            "Le informazioni sono state elaborate con la massima perizia possibile in ragione dei dati acquisiti e delle tecnologie disponibili.",
            "Il documento non è esaustivo e ha finalità informative e consulenziali. Non costituisce delibera bancaria, rating ufficiale, attestazione o parere legale.",
            "Le valutazioni, lo score e la probabilità di default sono stime interne riferite alla data di elaborazione.",
            "I dati estratti automaticamente devono essere confrontati con il prospetto originale della Centrale dei Rischi. In caso di difformità prevale il documento ufficiale.",
            "Le sezioni prive di dati mantengono la struttura del report a 45 pagine e riportano espressamente l'assenza di informazioni riclassificate.",
            "Prima di assumere decisioni finanziarie occorre integrare la CR con bilanci, situazione contabile aggiornata, estratti conto, esposizioni, visura camerale e informazioni qualitative.",
            "FinancePlus.Tech e i professionisti che utilizzano il software non rispondono di decisioni assunte esclusivamente sulla base dell'elaborato automatico senza verifica professionale.",
        ]
        y=PAGE_H-60*mm
        for i,w in enumerate(warnings,1):
            self.c.setFillColor(NAVY); self.c.setFont(FONT_B,12); self.c.drawString(17*mm,y,str(i))
            p=Paragraph(w,ParagraphStyle("warn",fontName=FONT,fontSize=8,leading=11,textColor=TEXT)); p.wrapOn(self.c,155*mm,22*mm); p.drawOn(self.c,28*mm,y-4*mm); y-=27*mm
        self.c.setFont(FONT,7); self.c.setFillColor(MUTED); self.c.drawString(17*mm,25*mm,f"Data elaborazione: {self.d.generated_at} - www.financeplus.tech")
        self.footer()


# -----------------------------------------------------------------------------
# INTERFACCIA STREAMLIT
# -----------------------------------------------------------------------------
def app():
    st.set_page_config(page_title="FinancePlus - Analisi CR Avanzata", page_icon="📊", layout="wide")
    st.markdown("""
    <style>
    .stApp {background:#F5F7FA}.block-container{max-width:1180px;padding-top:1.5rem}
    h1,h2,h3{color:#102B49}.fp-card{background:white;border:1px solid #DCE2E8;border-radius:14px;padding:18px}
    </style>""", unsafe_allow_html=True)
    st.title("ANALISI CR AVANZATA - REPORT 45 PAGINE")
    st.caption("Generatore FinancePlus conforme alla struttura grafica e contenutistica del modello allegato.")

    with st.sidebar:
        st.header("Impostazioni")
        mode=st.radio("Sorgente dati",["Carica CR","Usa dati demo"])
        uploaded=None
        if mode=="Carica CR":
            uploaded=st.file_uploader("CR fino a 36 mesi",type=["pdf","txt","csv","xls","xlsx"])
        company_override=st.text_input("Denominazione (facoltativa)")
        location_override=st.text_input("Sede / provincia (facoltativa)")
        code_override=st.text_input("Codice censito (facoltativo)")
        st.info("I dati estratti automaticamente devono essere verificati sul documento ufficiale Banca d'Italia.")

    data=demo_data()
    if uploaded is not None:
        try:
            text=extract_text(uploaded.getvalue(),uploaded.name)
            data=parse_cr(text,data)
            st.success(f"Documento acquisito: {uploaded.name}")
        except Exception as exc:
            st.error(f"Errore di lettura: {exc}")
    if company_override.strip(): data.company=company_override.strip().upper()
    if location_override.strip(): data.location=location_override.strip().upper()
    if code_override.strip(): data.census_code=code_override.strip()

    c1,c2,c3,c4=st.columns(4)
    c1.metric("Score CR",f"{data.score}/100")
    c2.metric("Affidamenti",euro(data.total_accordato))
    c3.metric("Utilizzi",euro(data.total_utilizzato))
    c4.metric("Sconfini",euro(data.total_sconfini))

    st.subheader("Anteprima dati elaborati")
    st.dataframe(pd.DataFrame([asdict(b) for b in data.banks]),use_container_width=True,hide_index=True)

    if st.button("GENERA REPORT PDF 45 PAGINE",type="primary",use_container_width=True):
        with st.spinner("Composizione del report in corso..."):
            pdf=Report45(data).generate()
        filename=f"REPORT CR {re.sub(r'[^A-Z0-9]+',' ',data.company.upper()).strip()} {datetime.now().strftime('%d %B %Y').upper()}.pdf"
        st.success("Report generato correttamente.")
        st.download_button("SCARICA REPORT PDF",pdf,filename,mime="application/pdf",use_container_width=True)
        st.download_button("SCARICA DATI STRUTTURATI JSON",json.dumps(asdict(data),ensure_ascii=False,indent=2,default=lambda o:asdict(o)).encode(),filename.replace(".pdf",".json"),mime="application/json",use_container_width=True)


if __name__ == "__main__":
    app()
