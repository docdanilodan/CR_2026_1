import json
from pathlib import Path
from financeplus_cr import parse_bytes, calculate

def test_demo_not_blocked():
    p=Path(__file__).parents[1]/"examples"/"dati_demo.json"
    r=calculate(parse_bytes(p.read_bytes(),p.name))
    assert not r.blocked
    assert len(r.periods)==1
    assert r.banks_latest
