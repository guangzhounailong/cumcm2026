"""从项目根目录运行：.venv/bin/python result/analysis/run_validation.py --question Q2

仅写本目录；原求解器、附件和正式结果不变。每组独立保存，可按指纹复用。
"""
import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from openpyxl import load_workbook

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for q in range(1, 5):
    sys.path.insert(0, str(ROOT / f'result/Q{q}'))
import solve_temperature_q1 as qt
import solve_moisture_q1 as qc
import q2_model as q2
import solve_moisture_q3 as q3
import q4_model as q4


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean(value):
    if isinstance(value, dict):
        return {k: clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def save(path, value):
    path.write_text(json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def signature():
    paths = [Path(m.__file__) for m in (qt, qc, q2, q3, q4)]
    paths += [Path(__file__), q2.ENVIRONMENT_FILE, q4.RADIUS_FILE]
    paths += list((ROOT / 'result').glob('Q*/result*.xlsx'))
    return {str(p.relative_to(ROOT)): digest(p) for p in paths}


class Balance:
    """按初始总量归一化，避免零失水初期分母趋零。"""
    def __init__(self, start=0., initial=None, thermal=False):
        self.second = start
        self.initial = initial
        self.thermal = thermal
        self.total = 0.
        self.maximum = 0.
        self.minimum = float('inf')
        self.final = None

    def __call__(self, second, values, weight, ambient):
        initial = self.initial
        if initial is None:
            initial = np.full_like(values, 28. if self.thermal else 2.55)
        capacity = 820 * 2600 if self.thermal else 1.
        transfer = 25. if self.thermal else 8e-7
        self.total += (second - self.second) * .02 * transfer * (ambient - values[-1])
        residual = capacity * np.dot(weight, values - initial) - self.total
        scale = capacity * abs(np.dot(weight, initial))
        self.maximum = max(self.maximum, abs(float(residual)) / scale)
        self.minimum = min(self.minimum, float(values.min()))
        self.second = second
        self.final = values.copy()


def cache_case(question, name, execute):
    folder = HERE / question
    folder.mkdir(parents=True, exist_ok=True)
    meta, arrays = folder / f'{name}.json', folder / f'{name}.npz'
    stamp = signature()
    if meta.exists() and arrays.exists():
        record = json.loads(meta.read_text())
        if record['signature'] == stamp:
            print(question, name, 'cached', flush=True)
            return record, dict(np.load(arrays))
    print(question, name, 'running', flush=True)
    start = time.perf_counter()
    record, data = execute()
    record.update(signature=stamp, elapsed_s=time.perf_counter()-start, name=name)
    np.savez_compressed(arrays, **data)
    save(meta, record)
    print(question, name, 'finished', round(record['elapsed_s'], 2), flush=True)
    return record, data


def run_q1(n, dt):
    bt, bc = Balance(thermal=True), Balance()
    t = qt.solve_temperature(qt.load_environment_temperature(), n, dt, observer=bt)[2]
    c = qc.solve_moisture(qc.load_environment_moisture(), n, dt, observer=bc)[2]
    return dict(cells=n, dt=dt, heat_balance=bt.maximum, mass_balance=bc.maximum,
                finite=bool(np.isfinite(t).all() and np.isfinite(c).all()), positive=bool((c>0).all())), dict(T=t, C=c)


def run_q2(n, dt, tight=False):
    balance = Balance()
    final = {}
    def observe(s, t, c, w, ambient):
        balance(s, c, w, ambient[1])
        final.update(T=t.copy(), C=c.copy())
    sol = q2.solve_coupled(q2.load_environment(), cells=n, dt=dt, observer=observe,
                          temperature_tolerance=1e-10 if tight else 1e-8,
                          moisture_tolerance=1e-12 if tight else 1e-10)
    return dict(cells=n, dt=dt, mass_balance=balance.maximum,
                max_picard=sol.max_picard_iterations, finite=bool(np.isfinite(sol.temperature).all() and np.isfinite(sol.moisture).all()),
                positive=bool((sol.moisture>0).all())), dict(T=sol.temperature, C=sol.moisture, final_T=final['T'], final_C=final['C'])


def run_q3(n, dt, late, mode='excel', flux='integral', tolerance=.01):
    restart = None
    if mode != 'excel':
        _, data = cache_case('Q2', f'restart_{n}_{dt}', lambda: run_q2(n, dt))
        t, c = data['final_T'], data['final_C']
        if mode == 'sampled':
            t = np.interp(np.linspace(0, 1, n+1), np.linspace(0, 1, 21), data['T'][-1])
            c = np.interp(np.linspace(0, 1, n+1), np.linspace(0, 1, 21), data['C'][-1])
        restart = (t, c, data['C'][60::60])
    initial = q3.load_restart(n)[1] if restart is None else restart[1]
    balance = Balance(10800., initial)
    def observe(s, t, c, w, ambient):
        balance(s, c, w, ambient[1])
    sol = q3.solve(n, dt, late, progress=False, restart=restart, observer=observe,
                   flux=flux, event_tolerance=tolerance)
    return dict(**sol.summary, mass_balance=balance.maximum, restart_mode=mode), dict(seconds=sol.seconds, C=sol.moisture)


def run_q4(group, n, dt, late, tolerance=.01):
    sol = q4.solve(group, n, dt, late, progress=False, event_tolerance=tolerance)
    return sol.summary, dict(seconds=sol.seconds, T=sol.temperature, C=sol.moisture)


def checks():
    results = {}
    for q in (2, 3, 4):
        process = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', str(ROOT/f'result/Q{q}'), '-p', 'test_*.py', '-v'], capture_output=True, text=True)
        (HERE/f'Q{q}_tests.txt').write_text(process.stdout+process.stderr)
        results[f'Q{q}_tests_pass'] = process.returncode == 0
    rng = np.random.default_rng(20260913)
    lo, up = rng.random(7), rng.random(7)
    diag, rhs = np.full(8, 4.), rng.random(8)
    mat = np.diag(diag)+np.diag(lo, -1)+np.diag(up, 1)
    expected = np.linalg.solve(mat, rhs)
    results['thomas_max_error'] = max(float(np.max(abs(q2.solve_tridiagonal(lo, diag, up, rhs)-expected))), float(np.max(abs(qc.solve_tridiagonal(lo, diag, up, rhs)-expected))), float(np.max(abs(qt.solve_factored_tridiagonal(qt.factor_tridiagonal(lo, diag, up), rhs)-expected))))
    # Q1保持生产方程，仅缩短平衡态算例时长，随后恢复。
    for module, solve, initial, key in [(qt, qt.solve_temperature, 28., 'T'), (qc, qc.solve_moisture, 2.55, 'C')]:
        previous = module.OUTPUT_SECONDS
        try:
            module.OUTPUT_SECONDS = 10
            values = solve(np.full(11, initial), cells=40, dt=.5)[2]
            results[f'Q1_equilibrium_{key}_max_error'] = float(np.max(abs(values-initial)))
        finally:
            module.OUTPUT_SECONDS = previous
    env = q2.Environment(np.arange(11), np.full(11, 28.), np.full(11, 2.55))
    sol = q2.solve_coupled(env, output_seconds=10, cells=40)
    results['Q2_equilibrium_T_max_error'] = float(np.max(abs(sol.temperature-28)))
    results['Q2_equilibrium_C_max_error'] = float(np.max(abs(sol.moisture-2.55)))
    book = load_workbook(ROOT/'CUMCM2026Problems/A题/附件/附件1.xlsx', read_only=True, data_only=True)
    raw = np.asarray(list(book.active.values)[1:], float)
    book.close()
    env = q2.load_environment(14400)
    results['interpolation_max_error_T_C'] = [float(np.max(abs(np.interp(env.time, raw[:,0], raw[:,j])-v))) for j,v in [(1,env.temperature),(2,env.moisture)]]
    results['signature'] = signature()
    save(HERE/'checks.json', results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--question', choices=['checks', 'Q1', 'Q2', 'Q3', 'Q4'], required=True)
    args = parser.parse_args()
    if args.question == 'checks':
        checks()
    elif args.question == 'Q1':
        for name,n,dt in [('base',640,1/64),('space_coarse',320,1/64),('space_fine',1280,1/64),('time_coarse',640,1/32),('time_fine',640,1/128)]:
            cache_case('Q1', name, lambda n=n,dt=dt: run_q1(n,dt))
    elif args.question == 'Q2':
        for name,n,dt in [('base',80,.5),('space_coarse',80,.125),('space_medium',160,.125),('fine',320,.125),('time_coarse',320,.5),('time_medium',320,.25)]:
            cache_case('Q2', name, lambda n=n,dt=dt: run_q2(n,dt))
        cache_case('Q2','tight',lambda: run_q2(80,.5,True))
    elif args.question == 'Q3':
        for name,n,dt,late,mode,flux,tol in [
            ('base',80,.5,10,'excel','integral',.01),
            ('sampled',80,.5,10,'sampled','integral',.01),
            ('direct',80,.5,10,'direct','integral',.01),
            ('space_medium',160,.5,10,'direct','integral',.01),
            ('space_fine',320,.5,10,'direct','integral',.01),
            ('time_coarse',160,1,20,'direct','integral',.01),
            ('time_fine',160,.25,5,'direct','integral',.01),
            ('event_tight',80,.5,10,'excel','integral',.001),
            ('harmonic80',80,.5,10,'excel','harmonic',.01),
            ('harmonic160',160,.5,10,'excel','harmonic',.01)]:
            cache_case('Q3',name,lambda n=n,dt=dt,late=late,mode=mode,flux=flux,tol=tol:run_q3(n,dt,late,mode,flux,tol))
    else:
        for group in 'ABCD':
            for name,n,dt,late in [('base',80,1,10),('space_medium',160,1,10),('time_medium',80,.5,5)]:
                cache_case('Q4',group+'_'+name,lambda group=group,n=n,dt=dt,late=late:run_q4(group,n,dt,late))
        for name,n,dt,late,tol in [('space_fine',320,1,10,.01),('time_fine',80,.25,2.5,.01),('joint',160,.5,5,.01),('event_tight',80,1,10,.001)]:
            cache_case('Q4','D_'+name,lambda n=n,dt=dt,late=late,tol=tol:run_q4('D',n,dt,late,tol))


if __name__ == '__main__':
    main()
