"""均匀径向收缩的材料坐标有限体积模型；温度内部单位为摄氏度。"""

import sys
import time
import hashlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from openpyxl import load_workbook

FOLDER = Path(__file__).resolve().parent
PROJECT_ROOT = FOLDER.parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "Code" / "Q2" / "Computation"))
import q2_model as q2

RADIUS_FILE = PROJECT_ROOT / "Data" / "附件2.xlsx"
GROUPS = {"A": (3, False), "B": (3, True), "C": (4, False), "D": (4, True)}
THRESHOLD = 0.15
SWITCH = 14400.0
GAUSS_X, GAUSS_W = np.polynomial.legendre.leggauss(16)
GAUSS_X = (GAUSS_X[:, None] + 1) / 2
GAUSS_W = GAUSS_W / 2


@dataclass
class Inputs:
    environment: q2.Environment
    radius_time: np.ndarray
    radii: np.ndarray
    means: tuple

    def radius(self, second, shrink=True):
        # 超出观测时段后，半径保持最后一个观测值。
        return float(np.interp(second, self.radius_time, self.radii)) if shrink else q2.RADIUS

    def ambient(self, second):
        if second > SWITCH:
            return self.means
        e = self.environment
        return tuple(float(np.interp(second, e.time, a)) for a in (e.temperature, e.moisture))


def load_inputs():
    environment = q2.load_environment(int(SWITCH))
    mask = environment.time >= q2.PLATEAU_START_SECONDS
    seconds = environment.time[mask]
    means = tuple(float(np.trapezoid(a[mask], seconds) / (seconds[-1] - seconds[0]))
                  for a in (environment.temperature, environment.moisture))
    if RADIUS_FILE.suffix.lower() == ".csv":
        raw = np.genfromtxt(RADIUS_FILE, delimiter=",", names=True, encoding="utf-8-sig")
        data = np.column_stack((raw["time_s"], raw["radius_cm"]))
    else:
        book = load_workbook(RADIUS_FILE, read_only=True, data_only=True)
        try:
            data = np.asarray(list(book.active.values)[1:], dtype=float)
        finally:
            book.close()
    if (data.ndim != 2 or data.shape[1] != 2 or not np.isfinite(data).all()
            or data[0, 0] != 0 or np.any(np.diff(data[:, 0]) <= 0)
            or np.any(data[:, 1] <= 0) or np.any(np.diff(data[:, 1]) > 0)
            or not np.isclose(data[0, 1] / 100, q2.RADIUS)):
        raise ValueError("附件2必须为从0秒、2 cm开始的递增时间、正值非增半径。")
    return Inputs(environment, data[:, 0], data[:, 1] / 100, means)


def provenance(inputs):
    """记录模型和输入指纹，避免混用不同批次的结果。"""
    model = hashlib.sha256(Path(__file__).read_bytes() + Path(q2.__file__).read_bytes()).hexdigest()
    digest = hashlib.sha256()
    for values in (inputs.environment.time, inputs.environment.temperature, inputs.environment.moisture,
                   inputs.radius_time, inputs.radii, inputs.means):
        digest.update(np.asarray(values, dtype=np.float64).tobytes())
    return {"model_sha256": model, "inputs_sha256": digest.hexdigest()}


def properties(c, appendix):
    if appendix == 3:
        return q2.density(c), q2.specific_heat(c), q2.thermal_conductivity(c)
    if appendix != 4:
        raise ValueError("物性附录只能为3或4。")
    fraction = c / (c + 1)
    return 760 + 90 * c, 1850 + 2150 * fraction, 0.12 + 0.20 * fraction


def diffusivity(c, t, appendix):
    if appendix == 3:
        return q2.moisture_diffusivity(c, t)
    if appendix != 4:
        raise ValueError("物性附录只能为3或4。")
    return 4.2e-4 * np.exp(-0.30 / c) * np.exp(-3850 / (t + 273.15))


def integrated_diffusivity(c, t, appendix):
    """用16点高斯积分计算相邻节点间的扩散系数。"""
    return GAUSS_W @ diffusivity(c[:-1] + GAUSS_X * np.diff(c),
                                 t[:-1] + GAUSS_X * np.diff(t), appendix)


class Stepper:
    def __init__(self, cells=80, appendix=4, mass_transfer=q2.MASS_TRANSFER_COEFFICIENT):
        if cells < 2 or appendix not in (3, 4) or mass_transfer < 0:
            raise ValueError("至少2段，物性附录为3/4，传质系数非负。")
        self.xi = np.linspace(0, 1, cells + 1)
        self.dx = 1 / cells
        inner = np.maximum(0, self.xi - self.dx / 2)
        outer = np.minimum(1, self.xi + self.dx / 2)
        self.weight = (outer**2 - inner**2) / 2
        self.mass_fraction = self.weight / self.weight.sum()
        self.faces = outer[:-1]
        self.appendix = appendix
        self.hm = mass_transfer
        self.max_iterations = 0

    def _solve(self, capacity, face_property, exchange, old, ambient):
        diagonal = q2._build_diagonals(capacity, face_property, self.faces,
                                      exchange, 1.0, self.dx)
        rhs = capacity * old
        rhs[-1] += exchange * ambient
        return q2.solve_tridiagonal(*diagonal, rhs)

    def advance(self, temperature, moisture, dt, radius, ambient):
        guess_t, guess_c = temperature.copy(), moisture.copy()
        for iteration in range(1, 81):
            rho, cp, k = properties(guess_c, self.appendix)
            # 经验密度只参与传热，不用于计算干物质质量。
            heat_capacity = rho * cp * self.weight / dt
            face_k = q2._harmonic_mean(k[:-1], k[1:]) / radius**2
            new_t = self._solve(heat_capacity, face_k,
                                q2.HEAT_TRANSFER_COEFFICIENT / radius, temperature, ambient[0])
            face_d = integrated_diffusivity(guess_c, new_t, self.appendix) / radius**2
            # 固定参考权重已守恒干物质，无需另加体积浓缩项。
            new_c = self._solve(self.weight / dt, face_d, self.hm / radius,
                                moisture, ambient[1])
            if not np.isfinite(new_t).all() or not np.isfinite(new_c).all() or np.any(new_c <= 0):
                raise RuntimeError("非有限状态或非正含水率。")
            converged = (np.max(np.abs(new_t - guess_t)) < 1e-8
                         and np.max(np.abs(new_c - guess_c)) < 1e-10)
            guess_t, guess_c = new_t, new_c
            if converged:
                self.max_iterations = max(iteration, self.max_iterations)
                return new_t, new_c
        raise RuntimeError("温湿Picard迭代80次未收敛，请减小步长。")

    def rate(self, c, radius, ambient_c):
        """计算单位干物质的排水速率，负值表示吸湿。"""
        return 2 * self.hm / radius * (c[-1] - ambient_c)


def locate_finish(stepper, t, c, second, dt, inputs, shrink, tolerance=0.01):
    low, high = 0.0, dt
    end_t, end_c = stepper.advance(t, c, high, inputs.radius(second + high, shrink),
                                  inputs.ambient(second + high))
    if c.max() < THRESHOLD or end_c.max() >= THRESHOLD:
        raise ValueError("事件区间需要未达标左端和已达标右端。")
    while high - low > tolerance:
        mid = (low + high) / 2
        mid_t, mid_c = stepper.advance(t, c, mid, inputs.radius(second + mid, shrink),
                                      inputs.ambient(second + mid))
        if mid_c.max() < THRESHOLD:
            high, end_t, end_c = mid, mid_t, mid_c
        else:
            low = mid
    return second + high, end_t, end_c, [second + low, second + high]


@dataclass
class Result:
    seconds: np.ndarray
    temperature: np.ndarray
    moisture: np.ndarray
    diagnostics: list
    summary: dict


def solve(group="D", cells=80, dt=1.0, late_dt=10.0, max_hours=240,
          event_tolerance=0.01, inputs=None, progress=True):
    if group not in GROUPS:
        raise ValueError("组别必须为A/B/C/D。")
    if not all(np.isfinite(v) and v > 0 for v in (dt, late_dt, max_hours, event_tolerance)):
        raise ValueError("步长、时限和事件容差必须为有限正数。")
    if event_tolerance >= min(dt, late_dt):
        raise ValueError("事件容差必须小于时间步长。")
    start = time.perf_counter()
    inputs = inputs or load_inputs()
    appendix, shrink = GROUPS[group]
    stepper = Stepper(cells, appendix)
    t, c = np.full(cells + 1, 28.0), np.full(cells + 1, 2.55)
    second, next_output, next_progress = 0.0, 60.0, 21600.0
    seconds, temperatures, moistures, diagnostics = [], [], [], []
    cumulative_outflow, max_residual, max_temporal_increase = 0.0, 0.0, 0.0
    # 前4小时让时间步准确落在环境和半径数据节点上。
    knots = np.unique(np.r_[inputs.environment.time, inputs.radius_time])

    def record():
        radius, ambient = inputs.radius(second, shrink), inputs.ambient(second)
        mean = float(stepper.mass_fraction @ c)
        diagnostics.append({
            "time_s": second, "radius_cm": radius * 100,
            "C_max": float(c.max()), "C_mean": mean, "C_center": float(c[0]),
            "C_surface": float(c[-1]), "C_center_surface_gap": float(c[0] - c[-1]),
            "C_range": float(np.ptp(c)), "q_kg_per_kg_s": float(stepper.rate(c, radius, ambient[1])),
            "temperature_lag_C": float(np.max(np.abs(t - ambient[0]))),
            "cumulative_outflow_kg_per_kg": cumulative_outflow,
            "mass_residual_relative": abs(mean - 2.55 + cumulative_outflow) / 2.55,
            "wettest_radius_cm": float(radius * stepper.xi[np.argmax(c)] * 100),
            "D_center_m2_s": float(diffusivity(c[0], t[0], appendix)),
            "D_surface_m2_s": float(diffusivity(c[-1], t[-1], appendix)),
        })
        seconds.append(second)
        temperatures.append(t.copy())
        moistures.append(c.copy())

    record()
    bracket = None
    while second < max_hours * 3600:
        knot_index = np.searchsorted(knots, second + 1e-8, side="right")
        next_knot = knots[knot_index] if knot_index < len(knots) else np.inf
        step_dt = min(dt if second < SWITCH else late_dt, next_output - second,
                      next_knot - second, max_hours * 3600 - second)
        new_second = second + step_dt
        new_t, new_c = stepper.advance(t, c, step_dt, inputs.radius(new_second, shrink),
                                      inputs.ambient(new_second))
        if new_c.max() < THRESHOLD:
            new_second, new_t, new_c, bracket = locate_finish(
                stepper, t, c, second, step_dt, inputs, shrink, event_tolerance)
        # 只累计最终接受时间步的排水量，不计入二分试算。
        cumulative_outflow += (new_second - second) * stepper.rate(
            new_c, inputs.radius(new_second, shrink), inputs.ambient(new_second)[1])
        residual = abs(float(stepper.mass_fraction @ new_c) - 2.55 + cumulative_outflow) / 2.55
        max_residual = max(max_residual, residual)
        max_temporal_increase = max(max_temporal_increase, float(np.max(new_c - c)))
        second, t, c = new_second, new_t, new_c
        if abs(second - next_output) < 1e-8 or bracket is not None:
            record()
            next_output += 60
        if progress and second >= next_progress:
            print(f"{group}：{second / 3600:.2f} h，最大含水率 {c.max():.6f}", flush=True)
            next_progress += 21600
        if bracket is not None:
            break
    if bracket is None:
        raise RuntimeError(f"{group}组在{max_hours} h内未达标，不生成伪终点。")
    summary = {
        **provenance(inputs),
        "group": group, "appendix": appendix, "shrink": shrink, "cells": cells,
        "nominal_early_dt_s": dt, "late_dt_s": late_dt,
        "early_dt_note": "前4h还在每秒插值节点截断，实际步长不超过1s。",
        "finish_seconds": second, "finish_hours": second / 3600,
        "event_bracket_seconds": bracket, "event_tolerance_seconds": event_tolerance,
        "max_final_moisture": float(c.max()), "final_radius_cm": inputs.radius(second, shrink) * 100,
        "ambient_means": list(inputs.means), "plateau_interval_seconds": [9164, 14400],
        "radius_extrapolated": bool(shrink and second > inputs.radius_time[-1]),
        "max_mass_residual_relative": max_residual,
        "max_material_temporal_moisture_increase": max_temporal_increase,
        "max_picard_iterations": stepper.max_iterations,
        "elapsed_seconds": time.perf_counter() - start,
    }
    return Result(np.asarray(seconds), np.asarray(temperatures), np.asarray(moistures), diagnostics, summary)


def physical_samples(c, radius, spacing_cm=0.1):
    """按固定距离取值，超出当前半径的位置留空。"""
    distances = np.arange(round(2 / spacing_cm) + 1) * spacing_cm / 100
    xi = np.linspace(0, 1, len(c))
    return [float(np.interp(min(r / radius, 1), xi, c)) if r <= radius + 1e-12 else None
            for r in distances] + [float(c[-1])]
