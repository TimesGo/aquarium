"""T6.2 离线正反例。光流掩码手工给定，测试不占显卡。"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
try:
    import numpy as np
    import flicker as f
    import flicker_fast as q
    from compare_flicker import compare
except ModuleNotFoundError as err:
    if err.name not in ('numpy','cv2','PIL','playwright'): raise
    raise unittest.SkipTest(f'未安装 {err.name}') from err


class Temporal(unittest.TestCase):
    def test_orbit_grid(self):
        # 只在转镜中段出现一次。裁框后仍用整幅画布与工作尺寸的比值定位采样频率。
        flat = np.full((192,320),100,'u1')
        grid = flat.copy()
        grid[32:160,80:240] = np.tile([110,100,90,100],40)
        seq = [flat,flat,grid,flat,flat]
        row = q.orbit_grid(seq,[80,32,160,128],[80,48])
        self.assertEqual(row['frame'],2)
        self.assertAlmostEqual(row['peak'],10,places=3)
        self.assertAlmostEqual(row['mean'],2,places=3)
        self.assertEqual(q.orbit_grid(seq,[0,32,64,128],[80,48])['peak'],0)
        with self.assertRaises(ValueError): q.orbit_grid(seq,[0,32,64,128],[320,192])

    def test_fixed_histograms(self):
        # 第 61 帧才换色。最后两张旧帧、新帧组成的两组三帧只能计入长段。
        a = np.full((4,5),32,'u1')
        result = q.fixed_histograms([a]*60+[a+60]*120)
        short,long = result['60'],result['180']
        self.assertEqual((short['p99'],short['pixels'],short['hist'][0]),(0,58*a.size,58*a.size))
        self.assertEqual((long['p99'],long['pixels'],long['hist'][60]),(60,178*a.size,2*a.size))
        self.assertAlmostEqual(long['jump'],2/178)

    def test_sway_detail(self):
        # 竖直细枝横移后被平均，叠上与枝条正交的条纹噪声也不能冒充清晰轮廓。
        still = np.full((64,64),50,'u1')
        still[:,30:34] = 160
        blurred = np.mean([np.roll(still,k,axis=1) for k in range(-4,5)],axis=0).astype('u1')
        bars = blurred.copy()
        bars[::2] += 60
        self.assertEqual(q.sway_detail(still,still),dict(edgeRatio=1,error=0))
        self.assertLess(q.sway_detail(blurred,still)['edgeRatio'],.4)
        self.assertEqual(q.sway_detail(bars,still)['edgeRatio'],q.sway_detail(blurred,still)['edgeRatio'])
        self.assertIsNone(q.sway_detail(still,still*0)['edgeRatio'])

    def test_sway_spots(self):
        # 连续斜坡、真实的明暗边界没有孤立极值。静态点阵即使时域差分为零也要能抓到。
        a = np.tile(np.arange(64,dtype='u1'),(64,1))
        a[:,32:] += 70
        self.assertEqual(q.sway_spots([a])['max'],0)
        dots = np.full_like(a,90)
        dots[4::8,4::8] += 26
        self.assertEqual(q.sway_spots([dots]*4)['p99'],26)
        self.assertEqual(q.sway_spots([255-dots]*4)['p99'],26)
        self.assertEqual(q.sway_spots([a,dots])['max'],26)
        self.assertIsNone(q.sway_spots([a[:5]]))

    def test_spot_candidates(self):
        # 左边是共用的细孔和一颗新亮粒，右下角才是多出来的密集暗点。
        ref = np.full((128,240),85,'u1')
        ref[::4,:96:4] = 140
        cur = ref.copy()
        cur[30,110] = 255
        cur[67::5,147::5] -= 5
        box = q.spot_candidates(cur,ref)[0]['box']
        self.assertGreaterEqual(box[0],140)
        self.assertGreaterEqual(box[1],59)
        self.assertEqual(q.spot_candidates(ref,cur),[])
        self.assertEqual(q.spot_candidates(ref,ref),[])
        with self.assertRaises(ValueError): q.spot_candidates(ref[:,:-1],ref)

    def test_scan_spots(self):
        with tempfile.TemporaryDirectory() as tmp:
            base,other = Path(tmp)/'base',Path(tmp)/'other'
            base.mkdir()
            other.mkdir()
            with self.assertRaises(ValueError): q.scan_spots(base,other)
            a = np.full((100,160),64,'u1')
            q.Image.fromarray(a).save(other/'cam.png')
            with self.assertRaises(ValueError): q.scan_spots(base,other)
            a[::5,::5] += 5
            q.Image.fromarray(a).save(base/'cam.png')
            self.assertGreater(q.scan_spots(base,other)['cam.png'][0]['score'],0)

    def test_sway_rim(self):
        # 原画里本来就有的亮边和一像素抗锯齿不计。只看轮廓外平坦区多出来的亮带。
        ref = np.full((48,64),75,'u1')
        ref[:,32:] = 180
        ref[:,32] = 210
        still = ref.copy()
        still[:,31] += 40
        water = (ref==75).astype('u1')
        self.assertEqual(q.sway_rim(still,ref,water)['p99'],0)
        trail = still.copy()
        trail[:,24:29] += 31
        self.assertEqual(q.sway_rim(trail,ref,water)['p99'],31)
        self.assertEqual(q.sway_rim(trail,ref,water)['ridge99'],31)
        # 水色整体略亮和多出一道窄亮线要分开看。
        self.assertEqual(q.sway_rim(still+5,ref,water)['ridge99'],0)
        self.assertEqual(q.sway_rim(trail,ref,water)['pixels'],q.sway_rim(still,ref,water)['pixels'])
        # 两根交叠的触手也有亮暗界线，不能把较暗的那一根认成水。
        self.assertIsNone(q.sway_rim(trail,ref,water*0))
        self.assertIsNone(q.sway_rim(trail,ref,water*0+1))

    def test_compare_sway(self):
        # 新版本即使运动、定格一起被抹平，也要和同一张清晰参照比。不同轨迹或时钟禁止混比。
        with tempfile.TemporaryDirectory() as tmp:
            ref,run = Path(tmp)/'ref',Path(tmp)/'run'
            ref.mkdir()
            run.mkdir()
            state = dict(track='a',flow=1,camera='cam_hero',time=2,boxes=[dict(box=[2,2,12,12])])
            for folder in ref,run: q.write(folder/'sway.json',state)
            image = np.full((16,16),72,'u1')
            image[:,7:9] = 200
            q.Image.fromarray(image).save(ref/'held.png')
            for name in 'held','moving':
                q.Image.fromarray(image*0+72).save(run/f'{name}.png')
            row = q.compare_sway(ref,[run])[str(run)][0]
            self.assertEqual(row['edgeRatio'],0)
            self.assertIsNone(row['blueRim'])
            # 掩码必须取自共用原画。若按运动帧找蓝水，被浅边染白的像素会漏测。
            rgb = np.full((16,16,3),[40,80,120],'u1')
            rgb[:,10:] = [220,183,163]
            q.Image.fromarray(rgb).save(ref/'held.png')
            rgb[:,4:7] = 135
            q.Image.fromarray(rgb).save(run/'moving.png')
            self.assertEqual(q.compare_sway(ref,[run])[str(run)][0]['blueRim']['p99'],62)
            for change in (dict(time=3),dict(track='b'),dict(flow=0),dict(camera='cam_isle')):
                q.write(run/'sway.json',{**state,**change})
                with self.assertRaises(ValueError): q.compare_sway(ref,[run])

    def test_local_flash(self):
        # 持续反转 96²（1080p 的 0.44%），全屏统计会放行，但局部必须准确定位。
        a = np.zeros((1080,1920),'u1')
        b = a.copy()
        b[128:224,192:288] = 255
        h = f.stats(f.raw_diff(a,b,a))
        self.assertTrue(f.judge(h,dict(p99=0)))
        self.assertAlmostEqual(h['jump'],96**2/a.size)
        lit = f.tiles(f.difference(a,b,a)>40)
        off = np.zeros_like(lit)
        local = f.local_peak([off,lit,lit,off,lit])
        self.assertEqual(local['peak'],dict(x=192,y=128,frame=3,jump=1))
        self.assertEqual(local['longest'],dict(x=192,y=128,end=4,triples=2))
        self.assertEqual(f.local_peak([off]*3)['longest']['triples'],0)
        self.assertEqual(f.tiles(np.ones((65,65),bool))[1,1],1)

    def test_common_and_occlusion(self):
        # 两侧独立残差都含一个很大的值，共同有效区只有一个像素，且无跳变。
        a = np.zeros((2,2),'u1')
        b = np.array([[0,21],[21,20]],'u1')
        d = np.array([[7,510],[45,0]],'f')
        masks = [np.array([[1,1],[0,0]],bool),np.array([[1,0],[1,0]],bool)]
        with patch.object(f,'compensated',side_effect=[(d,m) for m in masks]):
            rows = [f.measure_frame(2,a,b,a) for _ in masks]
        for row,stats in zip(rows,f.flow_pair(rows)):
            s = f.flow_summary([stats],[row['hist']])
            self.assertEqual(s['coverage'],.5)
            self.assertEqual(s['invalidJumpRate'],.5)
            self.assertEqual(s['shareOfJumpsExcluded'],.5)
            self.assertEqual(s['commonCoverage'],.25)
            self.assertEqual({k:s['common'][k] for k in ('p99','jump','pixels')},dict(p99=7,jump=0,pixels=1))
            self.assertEqual(s['compensated']['jump'],.5)
        with patch.object(f,'compensated',return_value=(d,~masks[0])):
            other = f.measure_frame(2,a,b,a)
        self.assertIsNone(f.flow_summary([f.flow_pair([rows[0],other])[0]],[rows[0]['hist']])['common'])

    def test_cache_and_sampling(self):
        a = np.zeros((3,4),'u1')
        with patch.object(f,'compensated',return_value=(a.astype('f'),np.ones_like(a,bool))),patch.object(f,'STRIDE',5):
            rows = {i:f.measure_frame(i,a,a,a) for i in range(2,9)}
        self.assertEqual([i for i in rows if 'flow' in rows[i]],[2,7])
        info = dict(key='k',lacks=['panda'],detail=3.5)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.npz'
            f.cache_rows(path,{'seg':rows},info)
            self.assertIsNone(f.load_rows(path,'wrong'))
            restored,actual = f.load_rows(path,'k')
            self.assertEqual(info,actual)
            for i,row in rows.items():
                for k,v in row.items(): np.testing.assert_array_equal(v,restored['seg'][i][k])

    def test_gain(self):
        # 画面整体反差大一半，允许逐帧差值同比变大；单靠逐帧乱闪抬高不了这个倍数。
        rng = np.random.default_rng(1)
        still = np.repeat(np.repeat(rng.integers(60,120,(40,60)),4,0),4,1).astype('f4')
        old = f.detail(still*180,180)
        self.assertAlmostEqual(f.gain(f.detail(still*1.5*180,180),old),1.5,places=2)
        flash = sum(still+rng.normal(0,12,still.shape) for _ in range(180))
        self.assertLess(f.gain(f.detail(flash,180),old),1.08)
        self.assertEqual(f.gain(f.detail(still*.5*180,180),old),1)
        a = dict(p99=8,jump=.002)
        self.assertTrue(f.judge(dict(p99=12,jump=.002),a,1.5))
        self.assertFalse(f.judge(dict(p99=13,jump=.002),a,1.5))
        self.assertFalse(f.judge(dict(p99=9,jump=.002),a))
        self.assertFalse(f.judge(dict(p99=8,jump=.01),a,1.5))          # 大跳变的门槛不随反差放宽

    def test_level(self):
        # 整数级 5 → 6 可能只涨了一成，也可能涨了近两成，按占比细分才分得开。
        def h(top,share):
            x = np.zeros(511,'i8'); x[top-1],x[top],x[top+1] = 98500,int(share),1500-int(share)
            return f.stats(x)
        old,near,far = h(5,1450),h(6,501),h(6,1450)
        self.assertEqual((old['p99'],near['p99'],far['p99']),(5,6,6))
        self.assertTrue(5<=old['level']+.5<=6 and near['level']>far['level'])
        self.assertTrue(f.judge(far,old,1.25) and not f.judge(near,old,1.2))
        self.assertTrue(f.judge(dict(old,level=old['level']+.05),old))         # 反差没变、整数级没涨，不为零头报错

    def test_fixed_has_no_flow(self):
        a = np.zeros((4,4),'u1')
        with patch.object(f,'compensated',side_effect=AssertionError): self.assertNotIn('flow',f.measure_frame(2,a,a,a,False))

    def test_replay(self):
        # 运动矢量依赖前后两组姿态，改掉上一帧一个分量也必须拦住。
        cam = 'cam_hero'
        record = {'tag':[[[{'pos':[0,1,2]}, {'panda':[[1.0]*32]}, 20.5, 0]]]}
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp)
            digest = f.save_track(dst,cam,record)
            self.assertEqual(f.read_track(dst,cam,digest),record)
            record['tag'][0][0][1]['panda'][0][16] = 0.01
            f.save_track(dst,cam,record)
            with self.assertRaises(ValueError): f.read_track(dst,cam,digest)

    def test_replay_inputs(self):
        a = dict(scene='classic',seeds={'fish':40},actualSize=[1920,1080],gpu='a',browser='b',
                 temporal=dict(step=1/60,warmup=60,assets='aa',flowStride=1,opencv='5'))
        f.same_inputs(a,copy.deepcopy(a))
        for obj,field in [(None,'scene'),(None,'actualSize'),(None,'seeds'),('temporal','assets'),('temporal','step')]:
            b = copy.deepcopy(a)
            (b[obj] if obj else b)[field] = 'mismatch'
            with self.assertRaises(ValueError): f.same_inputs(a,b)

    def test_compare(self):
        meta = dict(scene='classic',seeds={},actualSize=[1920,1080],gpu='a',browser='b',
                    temporal=dict(flowStride=1,step=1/60,warmup=60,opencv='5',assets='a',trajectory=dict.fromkeys(f.CAMERAS,'digest')))
        segments = {f'{c}-{k}-{n}':dict(current=dict(p99=8,jump=.005),diagnostics=dict(current=dict(triples=n-2)))
                    for c in f.CAMERAS for k in ('fixed','orbit') for n in (60,180)}
        before = meta,segments
        after = copy.deepcopy(before)
        self.assertTrue(all(v['passed'] for v in compare(before,after).values()))
        seg = 'cam_hero-fixed-60'
        after[1][seg]['current']['p99'] = 9
        self.assertFalse(compare(before,after)[seg]['passed'])
        for k in ['assets','trajectory','flowStride']:
            bad = copy.deepcopy(before)
            bad[0]['temporal'][k] = 'changed'
            with self.assertRaises(ValueError): compare(before,bad)
        after[1][seg]['diagnostics']['current']['triples'] = 12
        with self.assertRaises(ValueError): compare(before,after)


class Fast(unittest.TestCase):
    """快查：判据与挑缸，不占显卡"""
    def test_mote_camera_light_after_reset(self):
        cam = dict(pos=[0,1,2],tgt=[0,1,0],fov=30,light='blue')
        r = Mock(w=16,h=16,cams={'blue':cam},errors=[],out=Path('.'))
        r.ev.return_value = 620
        frames = [np.zeros((16,16),'u1')]*q.FRAMES
        with patch.object(q,'sequence',return_value=(frames,'same')), patch.object(q,'write'), patch('builtins.print'):
            q.motes(r,None,'blue',None)
        # 灯光在 reset 时回到白天，开、关微粒的两段都要重新套用同一盏蓝灯。
        self.assertEqual([c for c in r.mock_calls if c[0] in ('again','pose')],[call.again(None),call.pose(cam)]*2)
        self.assertEqual([c.args[1][0] for c in r.ev.call_args_list],[True,False])

    def test_mote_motion_and_blink(self):
        # 一颗粒子沿水平方向平移，背景有另一个独立的亮点。
        off = [np.zeros((20,24),'u1') for _ in range(6)]
        off[1][13,5] = 230
        on = [f.copy() for f in off]
        for i,img in enumerate(on): img[4,5+i] = 80
        smooth = q.mote_changes(on,off)
        self.assertEqual((smooth['peak']['level'],smooth['over20'],smooth['contrast']),(0,0,80))
        on[2][4,7] = 0
        blink = q.mote_changes(on,off)
        self.assertEqual(blink['peak'],dict(level=80,x=6,y=4,frame=2))
        self.assertEqual(blink['over20'],2)
        self.assertEqual(q.mote_changes(off,off)['contrast'],0)
        with self.assertRaises(ValueError): q.mote_changes(on,off[1:])

    def segment(self, level=2.0, bumps=0, by=3.0, track='a'):
        tiles = np.full((4,6,8),level)
        tiles[:,0,:bumps] += by
        hist = np.zeros(511,'i8'); hist[2] = 1000
        return dict(tiles=tiles,hist=hist,track=track,frames=[])

    def verdict(self, **new):
        return q.judge({'s':self.segment(**new)},{'s':self.segment()})['s']

    def test_judge(self):
        self.assertTrue(self.verdict()['passed'])
        self.assertTrue(self.verdict(bumps=1)['passed'])                 # 单独一块不算
        bad = self.verdict(bumps=2)
        self.assertFalse(bad['passed'])
        self.assertEqual((bad['tiles'],bad['worst']['before'],bad['worst']['after']),(2,2.0,5.0))
        self.assertTrue(self.verdict(bumps=8,by=.9)['passed'])           # 涨幅不到 1 级，肉眼看不出
        self.assertTrue(q.judge({'s':self.segment(20.0,8,4)},{'s':self.segment(20.0)})['s']['passed'])      # 不到 1.3 倍

    def test_changed_motion_is_not_compared_by_tile(self):
        row = self.verdict(bumps=8,track='b')
        self.assertFalse(row['comparable'])
        self.assertTrue(row['passed'])
