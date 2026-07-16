from __future__ import annotations
import argparse, json
from pathlib import Path
from financeplus_cr import parse_bytes, calculate, generate_pdf

def main():
    ap=argparse.ArgumentParser(description="FinancePlus CR Engine - parser, calcolo, PDF 45 pagine")
    ap.add_argument("input"); ap.add_argument("-o","--output",required=True); ap.add_argument("--audit-json"); ap.add_argument("--allow-blocked",action="store_true")
    args=ap.parse_args(); p=Path(args.input)
    parsed=parse_bytes(p.read_bytes(),p.name); result=calculate(parsed,strict=not args.allow_blocked)
    audit=Path(args.audit_json or Path(args.output).with_suffix(".audit.json")); audit.write_text(json.dumps(result.to_dict(),ensure_ascii=False,indent=2),encoding="utf-8")
    pdf=generate_pdf(result,allow_blocked=args.allow_blocked); Path(args.output).write_bytes(pdf)
    print(f"Creato: {args.output}\nAudit: {audit}")
if __name__=="__main__": main()
