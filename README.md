# FinancePlus CR Engine - 3 componenti

Architettura:
1. `financeplus_cr/parser.py`: lettura e normalizzazione della CR.
2. `financeplus_cr/engine.py`: aggregazioni, ranking, trend, score e audit.
3. `financeplus_cr/pdf_generator.py`: report PDF a 45 pagine con blocco di congruita.

## Avvio CLI
```bash
pip install -r requirements.txt
python main.py examples/dati_demo.json -o output/REPORT_CR_DEMO.pdf
```

## Streamlit
```bash
streamlit run app_streamlit_cr.py
```

La generazione viene bloccata se l'audit rileva errori gravi. Le sezioni non riclassificate sono indicate come non disponibili; non sono introdotti valori quantitativi dimostrativi nei report reali.
