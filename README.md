# FinancePlus CR Engine - 3 componenti

Struttura corretta per GitHub e Streamlit Cloud:

- `app_streamlit_cr.py`: applicazione Streamlit;
- `financeplus_cr/parser.py`: parser dei documenti CR;
- `financeplus_cr/engine.py`: calcoli, ranking, trend, score e audit;
- `financeplus_cr/pdf_generator.py`: generazione del report PDF;
- `requirements.txt`: dipendenze Python.

## Avvio locale

```bash
pip install -r requirements.txt
streamlit run app_streamlit_cr.py
```

## Streamlit Cloud

Nel campo **Main file path** selezionare esattamente:

```text
app_streamlit_cr.py
```

Il precedente errore `ModuleNotFoundError: No module named 'financeplus_cr'` era causato dall'assenza della cartella-package `financeplus_cr` nel repository.
