"""样板门禁量具要能拒绝缺样、坏样和恰好超过临界值的输入。"""
import unittest
try:
    import numpy as np
    from fishslice import (check_gain, thin_gain, check_spacing, fidelity, check_front_film,
                           check_steady, bad, check_contact, check_tissue, profiles, topology)
    from fishmove import history_reset, history_failures, slice_failures
except ModuleNotFoundError as err:
    if err.name not in ('numpy','PIL','cv2','playwright'): raise
    raise unittest.SkipTest(f'未安装 {err.name}') from err


class SliceTests(unittest.TestCase):
    def test_shot_rect(self):
        import base64
        from types import SimpleNamespace
        from fishmove import fish_rect, fish_pixels
        # 取样口径沿用全帧裁切，反向游过时也保持同一矩形。
        a,b = (70.5,80.6),(95.5,80.2)
        rect = fish_rect(dict(a=a,b=b),151,119)
        self.assertEqual(rect,[43,67,67,25])
        self.assertEqual(rect,fish_rect(dict(a=b,b=a),151,119))
        with self.assertRaises(ValueError):
            fish_rect(dict(a=a,b=a),151,119)

        image = np.arange(119*151*4,dtype='u1').reshape(119,151,4)
        def read(pixels):
            # 模拟 WebGPU 行末补齐和旧页面忽略矩形、仍返回全图的情形。
            h,w = pixels.shape[:2]
            buf = np.pad(pixels,((0,0),(0,-w%64),(0,0)),constant_values=255)
            pack = dict(w=w,h=h,data=base64.b64encode(buf.tobytes()))
            run = SimpleNamespace(w=151,h=119,ev=lambda js,arg:pack)
            return fish_pixels(run,rect)
        crop = image[67:92,43:110]
        for pix in (read(image),read(crop)):
            self.assertEqual(pix.dtype,np.float32)
            np.testing.assert_array_equal(pix,crop[:,:,:3])
        with self.assertRaises(ValueError):
            read(crop[:,:-1])

    def test_high_fin_margin(self):
        from fishmove import fish_rect
        # 荷兰草缸神仙鱼，原始十档窗口上下两边都压着鱼鳍。补拍保留原窗口和原相位。
        m = dict(a=(2028.9,874.5),b=(2193.9,874.5))
        self.assertEqual(fish_rect(m,3840,2160),[1847,792,445,165])
        self.assertEqual(fish_rect(m,3840,2160,96),[1847,696,445,357])
        self.assertEqual(fish_rect(m,3840,2160,1600),[1847,0,445,2160])
        with self.assertRaises(ValueError):
            fish_rect(m,3840,2160,-1)

    def test_gain_limits(self):
        zones = ('dorsal','ventral','tail')
        valid = {k:dict(on=1.15,gain=.15) for k in zones}
        check_gain([valid,valid])
        for bad in ([valid],[valid,{**valid,'tail':dict(on=1.149,gain=.149)}],
                    [valid,{**valid,'dorsal':dict(on=0,gain=float('nan'))}]):
            with self.assertRaises(ValueError):
                check_gain(bad)

    def test_thin_gain(self):
        mask = np.ones((60,100),bool)
        base = np.ones((60,100,3),'f4')
        for zone in thin_gain(base*1.14,base,mask).values():
            self.assertLess(zone['gain'],.15)
        # 全黑基线：看得见的透光算数，暗得显示不出来的不算；近零残值与正好为零结论一样
        for dark in (0,1e-8):
            check_gain([thin_gain(base*.008,base*dark,mask)]*2)
            with self.assertRaises(ValueError):
                check_gain([thin_gain(base*3e-4,base*dark,mask)]*2)
        with self.assertRaises(ValueError):
            thin_gain(base,base,~mask)

    def test_spacing(self):
        def run(values):
            q = dict(frames=3600, nearest=values)
            check_spacing(q)
            return q['spacingP05']
        self.assertEqual(run([.85]*3600), .85)
        for xs in ([],[.9]*3599,[.84]*181+[1]*3419,[np.nan]+[1]*3599):
            with self.assertRaises(ValueError):
                run(xs)

    def test_fidelity(self):
        linear = np.zeros((8,8,3),'f4')
        linear[...,0] = 1
        rough = np.linspace(.35,.45,64).reshape(8,8)
        def result(rgb):
            return fidelity(linear,np.broadcast_to(rgb,linear.shape),rough)
        self.assertTrue(result([1,.25,.25])['colorOK'])
        self.assertFalse(result([1,.26,.26])['colorOK'])
        self.assertTrue(result([1,0,.25])['colorOK'])
        self.assertFalse(result([1,.26,0])['colorOK'])
        self.assertFalse(fidelity(linear,linear,rough*0+.5)['roughOK'])
        with self.assertRaises(ValueError):
            fidelity(linear*0,linear,rough)

    def test_front_film(self):
        a = np.array([1,2,-1,4,5/256,6/256],dtype='f4')
        b = np.array([0,0,-1,0,5,6],dtype='f4')
        self.assertEqual(check_front_film(a,b),2)
        for wrong in (np.roll(b,1),np.zeros_like(b),b+0.01):
            with self.assertRaises(ValueError):
                check_front_film(a,wrong)
        with self.assertRaises(ValueError):
            check_front_film(b,b)

    def test_steady(self):
        ok = dict(startH=6,near=[2520]*5)
        check_steady([ok])
        for f in [dict(ok,startH=1.5),dict(ok,near=[3600]*4+[2519]),dict(ok,near=[3600]*4),
                  dict(ok,startH=np.nan),dict(ok,near=[np.nan]*5)]:
            with self.assertRaises(ValueError):
                check_steady([ok,f])

    def test_counterexamples(self):
        bad()

    def test_missing(self):
        with self.assertRaises(ValueError):
            profiles(np.ones((10,5)),np.ones((10,5)))
        with self.assertRaises(ValueError):
            topology(np.zeros((128,128)))
        with self.assertRaises(ValueError):
            slice_failures([])

    def test_film_history(self):
        old = np.zeros((5,5))
        old[2,2] = -1/32
        now = old.copy()
        vel = np.zeros((5,5,2))
        now[2,2] = -12/32                                      # 膜接着膜积累，不算露出背景
        self.assertEqual(history_reset(old,now,vel,reach=1),dict(exposed=0,missed=0))
        now[2,2] = 1/32
        self.assertEqual(history_reset(old,now,vel,reach=1),dict(exposed=1,missed=0))
        now[2,2] = 2/32                                        # 膜走了，背景却沿用膜的历史
        self.assertEqual(history_reset(old,now,vel,reach=1)['missed'],1)
        with self.assertRaises(ValueError):                    # 膜刚到，却沿用背景的历史
            history_reset(np.abs(old),-now,vel,reach=1)

    def test_moving_film_in_front_of_slow_leaves(self):
        # 速度图来自膜后的草叶。膜到膜时，当前帧龄为负，不能按草叶的速度要求它重启。
        old = np.zeros((9,9),'f')
        old[4,4] = -(1+8/32)
        now = old.copy()
        now[4,4] = -(1+9/32)
        vel = np.zeros((9,9,2),'f')
        vel[4,4,0] = .1/3840
        def check():
            return history_reset(old,now,vel,(3840,2160),reach=1)
        self.assertEqual((check()['slow'],check()['slowMissed']),(0,0))
        # 同一个位置，膜一旦移开必须按原阈值查。保留了两帧就得报错。
        now[4,4] = 2/32
        self.assertEqual((check()['slow'],check()['slowMissed']),(1,1))
        now[4,4] = 1/32
        self.assertEqual((check()['slow'],check()['slowMissed']),(1,0))

    def test_slow_leaf_revealed_by_slow_film(self):
        # 膜的上一帧速度档也可能是零。只要前一帧有膜，此刻确实露出背景，就必须舍弃历史。
        old = np.zeros((9,9),'f')
        old[4,4] = -6/32
        now = np.full_like(old,1/32)
        vel = np.zeros((9,9,2),'f')
        vel[4,4,1] = .2/2160
        def check():
            return history_reset(old,now,vel,(3840,2160),reach=1)
        self.assertEqual((check()['slow'],check()['slowMissed']),(1,0))
        now[4,4] = 2/32
        self.assertEqual(check()['slowMissed'],1)
        # 九宫格上界跨过 1/4 像素时，不断言历史落点。
        vel[4,5,0] = .26/3840
        self.assertEqual(check()['slow'],0)

    def test_history_capture_roundtrip(self):
        import base64
        from pathlib import Path
        import tempfile
        from types import SimpleNamespace
        from fishmove import read_history
        old = np.zeros((21,25,4),'f')
        old[10,11,3] = -1/32
        now = np.zeros_like(old)
        now[10,11,3] = 2/32
        vel = np.zeros((21,25,2),'f')
        vel[10,11,0] = .1/3840
        rect = [122,210,25,21]
        def frame(a):
            return dict(h=21,w=25,data=base64.b64encode(a.astype('<f2').tobytes()))
        with tempfile.TemporaryDirectory() as tmp:
            run = SimpleNamespace(out=Path(tmp),w=3840,h=2160,ev=lambda *_:map(frame,(old,now,vel)))
            count = read_history(run,rect,'main-00')
            self.assertEqual(count['slowMissed'],1)
            with np.load(run.out/'history-main-00.npz') as d:
                self.assertEqual(d['rect'].tolist(),rect)
                self.assertEqual(d['size'].tolist(),[3840,2160])
                self.assertEqual(history_reset(d['old'],d['now'],d['vel'],d['size']),count)

    def test_low_plants(self):
        """锦鲤石庭和苔石山的常规窗口都在草带上方，缺样时保留三处再补。"""
        from fishmove import slow_sites
        common = list(slow_sites('classic',[]))
        self.assertEqual(len(common),3)
        for scene,grass in [('pond',[-.62,.34,.74]),('donha',[1.75,.34,.74])]:
            rows = []
            sites = slow_sites(scene,rows)
            self.assertEqual([next(sites) for _ in range(3)],common)
            rows.append(dict(slow=1))
            self.assertEqual(list(sites),[])
            self.assertEqual(list(slow_sites(scene,[dict(slow=0)])),common+[grass])

    def test_extra_history(self):
        main = dict(exposed=5,slow=0,missed=0,slowMissed=0)
        extra = dict(main,slow=3)
        self.assertIsNone(history_failures([main],[extra]))
        self.assertTrue(history_failures([main],[]))
        self.assertTrue(history_failures([dict(main,exposed=0)],[extra]))
        self.assertTrue(history_failures([main],[dict(extra,slowMissed=1)]))
        self.assertTrue(history_failures([dict(main,missed=1)],[extra]))

    def test_thick_skin(self):
        gm = np.array([[[1,0,1,126],[0,0,1,128]]],dtype='u1')
        self.assertEqual(check_tissue(gm),1)
        gm[0,0,0]=0
        with self.assertRaises(ValueError):
            check_tissue(gm)
        with self.assertRaises(ValueError):
            check_tissue(gm[:,1:])

    def test_contact(self):
        hit = dict(gapTL=.02,atContact=1)
        check_contact([hit])
        for bad_hit in ([],[hit,dict(hit,gapTL=.020001)],[dict(hit,atContact=0)],[dict(hit,gapTL=float('nan'))]):
            with self.assertRaises(ValueError):
                check_contact(bad_hit)

    def test_nonfinite(self):
        rows = [dict(speed=i/10,fishTrail=1,noise=1,missed=0,slowMissed=0) for i in range(1,11)]
        rows[1]['noise'] = float('nan')
        self.assertEqual(slice_failures(rows),[.2])
        with self.assertRaises(ValueError):
            topology(np.full((20,20),np.nan))
