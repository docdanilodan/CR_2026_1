from __future__ import annotations

import re
import streamlit as st

from financeplus_cr import CongruityError, calculate, generate_pdf, parse_bytes

st.set_page_config(page_title="FinancePlus CR Engine", page_icon="📊", layout="wide")
st.title("FinancePlus - Motore CR in 3 componenti")
st.caption("Parser CR Banca d'Italia · motore di calcolo · generatore PDF")

uploaded = st.file_uploader(
    "Carica Centrale Rischi Banca d'Italia",
    type=["pdf", "txt", "csv", "xls", "xlsx", "json"],
)
strict = st.toggle("Blocca risultati incoerenti", value=True)

if uploaded is not None:
    try:
        parsed = parse_bytes(uploaded.getvalue(), uploaded.name)
        result = calculate(parsed, strict=strict)
    except Exception as exc:
        st.error(f"Impossibile analizzare il file: {exc}")
        st.stop()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Score", result.score)
    c2.metric("Rating", result.rating)
    c3.metric("Mesi analizzati", len(result.periods))
    c4.metric("Esito", "BLOCCATO" if result.blocked else "VALIDO")

    if parsed.warnings:
        for warning in parsed.warnings:
            st.warning(warning)

    st.subheader("Audit di congruità")
    st.json(result.to_dict(), expanded=False)

    try:
        pdf = generate_pdf(result)
        safe_company = re.sub(
            r"[^A-Z0-9]+", "_", (result.company or "SOGGETTO").upper()
        ).strip("_")
        st.download_button(
            "Scarica report PDF",
            data=pdf,
            file_name=f"REPORT_CR_{safe_company}.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    except CongruityError as exc:
        st.error(str(exc))
