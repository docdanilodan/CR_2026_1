import json, re
import streamlit as st
from financeplus_cr import parse_bytes, calculate, generate_pdf, CongruityError
st.set_page_config(page_title="FinancePlus CR Engine",layout="wide")
st.title("FinancePlus - Motore CR in 3 componenti")
f=st.file_uploader("Carica CR Banca d'Italia",type=["pdf","txt","csv","xls","xlsx","json"])
strict=st.toggle("Blocca risultati incoerenti",value=True)
if f:
    parsed=parse_bytes(f.getvalue(),f.name); result=calculate(parsed,strict=strict)
    c1,c2,c3,c4=st.columns(4); c1.metric("Score",result.score); c2.metric("Rating",result.rating); c3.metric("Mesi",len(result.periods)); c4.metric("Esito","BLOCCATO" if result.blocked else "VALIDO")
    st.subheader("Audit di congruita"); st.json(result.to_dict())
    try:
        pdf=generate_pdf(result)
        name="REPORT_CR_"+re.sub(r"[^A-Z0-9]+","_",(result.company or "SOGGETTO").upper()).strip("_")+".pdf"
        st.download_button("Scarica report PDF 45 pagine",pdf,name,"application/pdf",use_container_width=True)
    except CongruityError as e: st.error(str(e))
