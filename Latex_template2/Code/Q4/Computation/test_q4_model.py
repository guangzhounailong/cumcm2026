"""检查问题四的守恒关系、边界、终点和结果导出。"""

import tempfile
import unittest
from pathlib import Path

import numpy as np
from openpyxl import load_workbook

import q4_model as q4
import solve_moisture_q4 as output


class Q4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = q4.load_inputs()

    def test_appendix4_and_kelvin(self):
        c, t = np.array([0.15, 2.55]), np.array([50.0, 28.0])
        rho, cp, k = q4.properties(c, 4)
        np.testing.assert_allclose(rho, [773.5, 989.5])
        np.testing.assert_allclose(cp, 1850 + 2150 * c / (1 + c))
        np.testing.assert_allclose(k, 0.12 + 0.20 * c / (1 + c))
        np.testing.assert_allclose(q4.diffusivity(c, t, 4),
                                   4.2e-4 * np.exp(-0.30 / c - 3850 / (t + 273.15)), rtol=1e-14)

    def test_input_radius_interpolation_and_environment_switch(self):
        self.assertAlmostEqual(self.inputs.radius(900), 0.019365)
        self.assertAlmostEqual(self.inputs.radius(21600), 0.01374)
        self.assertAlmostEqual(self.inputs.radius(300000), 0.01198)
        self.assertEqual(self.inputs.radius(21600, False), 0.02)
        self.assertEqual(self.inputs.ambient(14400)[0], self.inputs.environment.temperature[-1])
        self.assertEqual(self.inputs.ambient(14400.1), self.inputs.means)
        self.assertEqual([round(v, 4) for v in self.inputs.means], [50.0020, 0.0500])

    def test_closed_uniform_shrink_does_not_change_dry_basis_moisture(self):
        step = q4.Stepper(40, mass_transfer=0)
        t, c = np.full(41, 50.0), np.full(41, 0.7)
        for radius in [0.02, 0.018, 0.014, 0.01198]:
            t, c = step.advance(t, c, 10, radius, (50, 0.05))
            np.testing.assert_allclose(c, 0.7, rtol=0, atol=1e-12)
            # 干密度比与体积缩放在这里相互抵消。
            current_volume = radius**2 * step.weight
            np.testing.assert_allclose(current_volume * (0.02 / radius)**2,
                                       0.02**2 * step.weight, rtol=1e-14)

    def test_closed_nonuniform_diffusion_preserves_mass(self):
        step = q4.Stepper(40, mass_transfer=0)
        c = np.linspace(0.3, 0.1, 41)
        _, new = step.advance(np.full(41, 50.0), c, 10, 0.014, (50, 0.05))
        self.assertAlmostEqual(float(step.mass_fraction @ (new - c)), 0, delta=1e-12)
        self.assertLessEqual(new.max(), c.max())
        self.assertGreaterEqual(new.min(), c.min())

    def test_open_shrink_mass_balance_and_adsorption(self):
        for appendix in [3, 4]:
            step = q4.Stepper(40, appendix)
            for ambient_c in [0.05, 0.4]:
                c = np.linspace(0.3, 0.1, 41)
                _, new = step.advance(np.full(41, 50.0), c, 5, 0.014, (50, ambient_c))
                loss = 5 * step.rate(new, 0.014, ambient_c)
                self.assertAlmostEqual(float(step.mass_fraction @ (new - c)), -loss, delta=1e-12)
                if ambient_c == 0.4:
                    self.assertLess(loss, 0)

    def test_fixed_radius_matches_existing_integral_step(self):
        import sys
        sys.path.insert(0, str(q4.PROJECT_ROOT / "Code" / "Q3" / "Computation"))
        import solve_moisture_q3 as q3
        old, new = q3.Stepper(40), q4.Stepper(40, 3)
        t, c = np.linspace(49, 50, 41), np.linspace(0.3, 0.06, 41)
        expected = old.advance(t, c, 5, (50, 0.05), flux="integral")
        actual = new.advance(t, c, 5, 0.02, (50, 0.05))
        for a, b in zip(actual, expected):
            np.testing.assert_allclose(a, b, rtol=0, atol=1e-10)

    def test_integral_face_accuracy_both_appendices(self):
        c, t = np.array([0.15, 0.05, 0.051]), np.array([49.5, 50.0, 50.1])
        x, w = np.polynomial.legendre.leggauss(64)
        for appendix in [3, 4]:
            expected = w / 2 @ q4.diffusivity(c[:-1] + (x[:, None] + 1) / 2 * np.diff(c),
                                              t[:-1] + (x[:, None] + 1) / 2 * np.diff(t), appendix)
            np.testing.assert_allclose(q4.integrated_diffusivity(c, t, appendix), expected, rtol=1e-10)

    def test_event_checks_noncentral_maximum(self):
        class LinearStepper:
            def advance(self, temperature, moisture, dt, radius, ambient):
                return temperature, moisture - dt * 0.001

        end, _, c, bracket = q4.locate_finish(LinearStepper(), np.full(3, 50.0),
                                             np.array([0.155, 0.17, 0.16]), 20000, 30,
                                             self.inputs, True, 0.001)
        self.assertLess(c.max(), 0.15)
        self.assertLessEqual(bracket[0], 20020)
        self.assertGreaterEqual(end, 20020)
        self.assertLessEqual(bracket[1] - bracket[0], 0.001)

    def test_physical_sampling_outside_is_missing(self):
        c = np.linspace(0.5, 0.1, 81)
        values = q4.physical_samples(c, 0.01374)
        self.assertAlmostEqual(values[10], 0.5 - 0.4 * 0.01 / 0.01374)
        self.assertTrue(all(v is None for v in values[14:21]))
        self.assertEqual(values[-1], 0.1)

    def test_factorial_identity(self):
        effects = output.factorial_effects(dict(A=50, B=30, C=70, D=40))
        self.assertEqual(effects["interaction_h"], -10)
        self.assertEqual(effects["total_D_minus_A_h"], effects["shrink_appendix3_h"]
                         + effects["properties_fixed_h"] + effects["interaction_h"])

    def test_stage_half_loss_and_nonmonotone_fallback(self):
        seconds = np.array([0, 14400, 18000, 21600, 25200], dtype=float)
        diagnostics = [{"C_mean": c, "C_center_surface_gap": 0.2,
                        "radius_cm": 2 - i * 0.1, "temperature_lag_C": 1.0}
                       for i, c in enumerate([2.55, 1.0, 0.7, 0.4, 0.2])]
        result = q4.Result(seconds, np.empty(0), np.empty(0), diagnostics, {"group": "D"})
        rows, _ = output.stage_statistics(result)
        self.assertEqual(len(rows), 3)
        self.assertAlmostEqual(rows[1]["mean_moisture_drop"], 0.4)
        self.assertAlmostEqual(rows[2]["mean_moisture_drop"], 0.4)
        self.assertAlmostEqual(sum(r["duration_h"] for r in rows), 7)
        diagnostics[2]["C_mean"] = 1.1
        rows, _ = output.stage_statistics(result)
        self.assertEqual(len(rows), 2)
        self.assertIn("非单调", rows[1]["stage"])

    def test_template_output_and_four_decimal_storage(self):
        seconds = np.array([0, 60, 120.005])
        c = np.tile(np.linspace(0.149999, 0.050001, 21), (3, 1))
        diagnostics = [{"radius_cm": r} for r in [2, 1.9, 1.2]]
        result = q4.Result(seconds, c.copy(), c, diagnostics, {})
        with tempfile.TemporaryDirectory() as temp:
            output.write_main_outputs(result, Path(temp))
            book = load_workbook(Path(temp) / "result4.xlsx")
            sheet = book.active
            self.assertEqual(len(book.sheetnames), 1)
            self.assertEqual(sheet.max_row, 3)
            self.assertEqual(sheet.max_column, 23)
            self.assertEqual(sheet.cell(3, 1).value, 120.005)
            self.assertEqual(sheet.cell(1, 23).value, "药材表面")
            # 收缩后，1.3 cm已经落在药材外部。
            self.assertIsNone(sheet.cell(3, 15).value)
            self.assertEqual(sheet.cell(3, 23).value, 0.05)
            self.assertEqual(sheet.cell(3, 2).value, 0.15)
            self.assertEqual(sheet.cell(3, 2).number_format, "0.0000")
            book.close()

    def test_time_limit_is_not_reported_as_finish(self):
        with self.assertRaisesRegex(RuntimeError, "未达标"):
            q4.solve(cells=20, max_hours=0.001, inputs=self.inputs, progress=False)

    def test_report_sections_replace_without_losing_other_sections(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            output.write_report_section(folder, "table6", "表6原文")
            output.write_report_section(folder, "analysis", "分析原文")
            output.write_report_section(folder, "analysis", "分析更新")
            report = (folder / "分析报告.md").read_text()
            self.assertIn("表6原文", report)
            self.assertIn("分析更新", report)
            self.assertNotIn("分析原文", report)
            self.assertEqual(report.count("<!-- analysis:start -->"), 1)

    def test_analysis_exports_only_merged_files_and_invalidates_old_validation(self):
        diagnostics = [dict(time_s=t, C_mean=c, C_max=c, C_center_surface_gap=0.1,
                            q_kg_per_kg_s=0.001, radius_cm=2, temperature_lag_C=1)
                       for t, c in [(0, 2.55), (60, 0.1)]]
        results = {g: q4.Result(np.array([0., 60.]), np.empty(0), np.empty(0), diagnostics,
                               dict(group=g, finish_hours=1/60, final_radius_cm=2,
                                    max_mass_residual_relative=0)) for g in "ABCD"}
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            output.write_json(folder / "分析数据.json", {"validation": {"old": True}})
            output.write_analysis(results, folder)
            self.assertEqual({p.name for p in folder.iterdir()},
                             {"分析数据.json", "分析报告.md", "过程诊断.csv"})
            data = output.read_analysis_data(folder)
            self.assertEqual(set(data["summaries"]), set("ABCD"))
            self.assertEqual(set(data["stages"]), set("ABCD"))
            self.assertIn("effects", data)
            self.assertNotIn("validation", data)
            output.write_analysis({"D": results["D"]}, folder)
            self.assertNotIn("effects", output.read_analysis_data(folder))

if __name__ == "__main__":
    unittest.main()
