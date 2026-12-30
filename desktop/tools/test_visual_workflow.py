"""离线单测覆盖参考图色差。
不依赖浏览器与显卡：python -X utf8 -m unittest desktop/tools/test_visual_workflow.py
"""
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

has = lambda *names: all(importlib.util.find_spec(n) for n in names)


@unittest.skipUnless(has("numpy", "PIL"), "色差测试需要 numpy 和 Pillow")
class ColorStatsTests(unittest.TestCase):
    def test_hue_wraparound_and_luma_delta(self):
        import numpy as np
        import colorstats

        # 构造一张偏暖红（色相 ~10°）与一张偏紫红（色相 ~350°）的纯色图，验证跨 0° 环形色相角差为 +20° 左右
        warm_red = np.full((64, 64, 3), (220, 60, 30), dtype=np.uint8)
        cool_red = np.full((64, 64, 3), (220, 30, 60), dtype=np.uint8)
        res = colorstats.compare_arrays(warm_red, cool_red)
        self.assertIsNotNone(res["delta"]["hueDeg"])
        self.assertGreater(res["delta"]["hueDeg"], 10.0)
        self.assertLess(res["delta"]["hueDeg"], 30.0)
        self.assertIn("主色相", res["summary"])

        # 灰阶图不应误报色相
        gray = np.full((32, 32, 3), 120, dtype=np.uint8)
        g_stats = colorstats.image_stats(gray)
        self.assertIsNone(g_stats["dominantHueDeg"])
        self.assertAlmostEqual(g_stats["luma"]["p50"], 120.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
