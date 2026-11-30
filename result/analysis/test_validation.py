"""检验诊断工具本身，避免把守恒检查的实现错误当成求解器结果。"""
import unittest
import numpy as np
from run_validation import Balance
from build_report import difference, profile_difference


class DiagnosticTests(unittest.TestCase):
    def test_balance_accepts_exact_flux_and_detects_storage_error(self):
        initial=np.array([2.55,2.55])
        weight=np.array([.0001,.0001])
        dt, ambient, transfer=10., .05, .02*8e-7
        surface=(weight.sum()*2.55+dt*transfer*ambient)/(weight.sum()+dt*transfer)
        exact=np.full(2,surface)
        check=Balance(initial=initial)
        check(dt,exact,weight,ambient)
        self.assertLess(check.maximum,1e-14)
        bad=Balance(initial=initial)
        corrupted=exact.copy(); corrupted[0]+=.01
        bad(dt,corrupted,weight,ambient)
        self.assertGreater(bad.maximum,.001)

    def test_difference_reports_early_surface_not_just_paper_points(self):
        a={'T':np.zeros((11,21)), 'C':np.ones((11,21))}
        b={k:v.copy() for k,v in a.items()}
        b['C'][1,-1]+=.1
        result=difference(a,b,[5,10])
        self.assertAlmostEqual(result['C_max'],.1)
        self.assertEqual(result['C_paper'],0)
        self.assertEqual(result['C_location'],[1,20])

    def test_interpolation_error_is_separate_from_common_nodes(self):
        coarse={'seconds':np.array([21600.]),'C':np.linspace(0,1,3)[None,:]**2}
        fine={'seconds':np.array([21600.]),'C':np.linspace(0,1,5)[None,:]**2}
        result=profile_difference(coarse,fine)
        self.assertEqual(result['C_common_nodes_max'],0.)
        self.assertAlmostEqual(result['C_profile_max'],.0625)


if __name__=='__main__': unittest.main()
