"""Q1旧工作簿差异诊断：直接使用原始附件线性插值，不经五位小数中间表。"""
import argparse
import hashlib
from pathlib import Path
import numpy as np
from openpyxl import load_workbook
from run_validation import ROOT, qt, qc, Balance, cache_case


def execute(decimals=None):
    source=ROOT/'CUMCM2026Problems/A题/附件/附件1.xlsx'
    book=load_workbook(source,read_only=True,data_only=True)
    raw=np.array(list(book.active.values)[1:],float)
    book.close()
    seconds=np.arange(1801)
    bt,bc=Balance(thermal=True),Balance()
    environments=[np.interp(seconds,raw[:,0],raw[:,j]) for j in (1,2)]
    if decimals is not None:
        environments=[np.array([round(float(v),decimals) for v in a]) for a in environments]
    t=qt.solve_temperature(environments[0],observer=bt)[2]
    c=qc.solve_moisture(environments[1],observer=bc)[2]
    return dict(cells=640,dt=1/64,heat_balance=bt.maximum,mass_balance=bc.maximum,
                input_mode=f'原始附件插值；小数位={decimals}；全1800秒',
                raw_source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                audit_code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()),dict(T=t,C=c)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--decimals',type=int,choices=[4])
    args=parser.parse_args()
    cache_case('Q1','raw_input' if args.decimals is None else 'four_decimal_input',lambda:execute(args.decimals))
