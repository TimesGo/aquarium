"""观赏鱼原图、分层取色与静息网格。没有本机导出资产时也检查仓库里的素材和标定。"""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

try:
    import numpy as np
    from PIL import Image
except ModuleNotFoundError as err:
    if err.name not in ('numpy','PIL'): raise
    raise unittest.SkipTest(f'未安装 {err.name}') from err

with mock.patch.object(sys,'path',[str(Path(__file__).resolve().parents[1]/'scripts/fish'),*sys.path]):
    import build
    import facemap
    import guppy_maps
    import motion
    import portrait
    import loft
    import fins
    from portrait_points import PORTRAITS, VIEWS, FAR_MARKS, TAIL_SPAN
    from ornamental import COATS, FIN_BANDS, fin_band
    from ornamental_maps import fin_rays, flank_skin, pigment_layer, ranchu_skin, wen_regions, write_atlas


def bands(name):
    """按鳍类和左右关节找出成品网格实际读到的横向区间。"""
    _,_,view = motion.mesh(name)
    part,side = view('_FIN')[1][:,0],view('_PIV')[1][:,1]
    u = view('TEXCOORD_0')[1][:,0]
    result = {}
    for kind in range(1,6):
        for sign in (-1,1):
            pick = (part==kind) & (np.where(side<0,-1,1)==sign)
            if pick.any(): result[kind,sign] = (u[pick].min(),u[pick].max())
    return result


class PortraitTests(unittest.TestCase):
    def test_guppy_writes_mapped_skin(self):
        """从真实烘焙入口调到图集写入，免得只测旧成品，漏掉共用接口变动。"""
        with mock.patch.object(guppy_maps,'write_atlas',autospec=True) as write:
            guppy_maps.bake()
        write.assert_called_once()
        name,relief,_,regions,flank = write.call_args.args
        self.assertEqual(name,'guppy')
        self.assertIsNone(regions)
        self.assertEqual(relief.shape, (752,2048))
        self.assertTrue(np.isfinite(relief).all())
        self.assertTrue((flank[376]>.99).all())
        np.testing.assert_allclose(flank[16],-1,atol=.001)

    def test_koi_requires_face_before_writing(self):
        with self.assertRaisesRegex(ValueError,'锦鲤图集'):
            write_atlas('koi',None,None,None,None)

    def test_guppy_dorsal_sweep(self):
        """蓝草的轮廓保留在主网格，红礼服的背鳍后缘跟随本尾。"""
        rows = loft.dorsal_sweep('guppy')
        self.assertEqual(len(rows),len(COATS['guppy']))
        self.assertEqual(rows[0][2],0)
        self.assertGreater(rows[1][2],0)
        for coat,(start,end,extra,_) in zip(COATS['guppy'],rows):
            marks = PORTRAITS['guppy'][coat]
            x0,x1 = (marks['outline'][i][0] for i in (0,-1))
            x = max(r[2] for r in marks['fins']['Dorsal'])
            self.assertAlmostEqual((x-x0)/(x1-x0),end+extra,places=5)
            self.assertTrue(start<end)
        self.assertIsNone(loft.dorsal_sweep('gold'))

    def test_flank_color_and_thickness(self):
        """同色上下受光不同。黑斑遮光，暖腹和银腹仍透，不能把银鳞调成橙色。"""
        body = np.tile(np.array([[220,82,23],[192,192,192],[35,35,35]],'f'),(3,1,1))
        for name in ('gold','koi','guppy'):
            with self.subTest(name=name):
                color,thick = flank_skin(name,body,body.copy(),np.array([[1],[0],[-1]],'f'))
                self.assertLess(color[0,1].mean(),color[2,1].mean())
                self.assertLess(np.ptp(color[1,1]),14)
                self.assertTrue((thick[2]<thick[0]).all())
                self.assertGreater(thick[1,2],thick[1,0])
                self.assertLess((1-thick.min())*.12+2/255,.075)

    def test_koi_muzzle_in_profile(self):
        """鼻梁先鼓起再收回上唇，口角在眼与吻的中间。距离按侧面图换成标准体长。"""
        outline,verts,*_ = loft.body('koi')
        n = len(outline)
        start = 1+len(loft.STATIONS['koi'])
        def profile(row,j=0):
            x,_,z = verts[(start+row)*n+j][0]
            return np.array([.5-x,z])*loft.FORM['koi'][0]
        nose = profile(-1)
        # 侧图宽 1344，眼心 (185,387)、吻端 (76,425)，眼前约 100 像素处的鼻梁不能缩成一根尖锥。
        self.assertLess(nose[0],.015)
        self.assertGreater(nose[1],.026)
        upper = profile(3)
        corner = profile(3,n//4)
        self.assertGreater(corner[0]-upper[0],.037)
        self.assertLess(corner[1],upper[1]-.012)
        self.assertGreater(profile(3,n//2)[0]-upper[0],.006)

    def test_ryukin_shoulder(self):
        """眼后至鳃盖持续向上，不能先压出一段平台再陡升。"""
        s,_,back,_ = np.asarray(loft.STATIONS['gold'][::-1]).T
        eye,gill = loft.FORM['gold'][1],loft.GILL['gold']
        span = (s>=eye)&(s<=gill)
        steps = np.diff(back[span])/np.diff(s[span])
        slope = (back[span][-1]-back[span][0])/(gill-eye)
        self.assertGreater(steps.min(),slope*.5)
        self.assertLess(steps.max(),slope*1.6)

    def test_gill_rise(self):
        """背峰高度相同也可能起背太晚。以鳃盖为锚点，比较鳃前和鳃后两段平均坡度。"""
        for name in ('gold','ranchu'):
            with self.subTest(name=name):
                s,_,back,_ = np.asarray(loft.STATIONS[name][::-1]).T
                gill = loft.GILL[name]
                # 鳃盖的上端在后缘之前。越过上端就该隆起，不能等到整片鳃盖之后才加速。
                a,b,c = np.interp([gill-.125,gill-.035,gill+.055],s,back)
                self.assertGreater(b-a,c-b)

    def test_ranchu_wen_edge(self):
        """从顶面转到两颊，肉瘤末瓣要在鳞背前收口。只看整段背坡会漏掉局部被磨平的情况。"""
        _,verts,*_ = loft.body('ranchu')
        p = np.asarray([v[0] for v in verts])*loft.FORM['ranchu'][0]
        u,v = np.asarray([v[1] for v in verts]).T
        s = (u-48)/3900
        # 侧照和俯视量到的后缘，坐标从控制笼吻端起算。斜向外法线同时包含高度与半宽。
        for j,edge in [(0,.244),(2,.253),(-2,.253),(4,.271),(-4,.271)]:
            with self.subTest(j=j):
                a = j*np.pi/16
                here = np.isclose((v-752)/720,np.sign(j)*loft.arc_v(np.cos(a)))
                row = np.where(here & (s>.19) & (s<.34))[0]
                row = row[np.argsort(s[row])]
                self.assertTrue(np.all(np.diff(s[row])>0))
                if j: self.assertTrue(np.all(j*p[row,1]>0))
                radius = p[row,1]*np.sin(a)+p[row,2]*np.cos(a)
                lip,fold,back = np.interp(edge+np.array([-.012,0,.014]),s[row],radius)
                self.assertGreater(lip-fold,.004)
                self.assertGreater(back-fold,.004)

    def test_ranchu_front_pads(self):
        """鼻侧圆瓣、前额和颊垫的迎面部分应取正面原片。眼睛与冠背交界不能糊上正面图。"""
        s = np.array([[.024,.038,.12,.25]],'f')
        angle = np.arange(-9,10,dtype='f')[:,None]*np.pi/9
        sheet = np.zeros((720,720,4),'f')
        sheet[367:,:330,0] = 1
        sheet[367:,330:,1] = 1
        sheet[:,:,3] = 1
        for view in PORTRAITS['ranchu'].values():
            with self.subTest(image=view['image']):
                base = np.zeros((len(angle),s.size,3),'f')
                weight = portrait.front('ranchu',view,sheet,s,angle,base)
                self.assertGreater(weight[9,2,0],.8)
                for sign in (-1,1):
                    for j in (2,4,6):
                        self.assertGreater(weight[9+sign*j,0,0],.75)
                    self.assertGreater(weight[9+sign*6,1,1],.65)
                    self.assertLess(weight[9+sign*4,2].max(),.01)
                np.testing.assert_array_equal(weight[:,-1],0)

    def test_ranchu_wen_volume(self):
        """从成品网格回读的断面上看鼻瓣是否鼓出、唇尖是否仍露出，额侧是否包到眼眶外。"""
        s = np.array([[0,.024,.152]],'f')
        a = np.linspace(0,np.pi,10,dtype='f')[:,None]
        fore,z,width = portrait.face_coords('ranchu',s,a)
        radius = loft.FORM['ranchu'][2]
        # s 越小越向前。鼻瓣夹在鼻孔下沿和下颊之间，不能挡住前方活动的上唇。
        nose = fore[4,1]
        self.assertGreater(min(fore[3,1],fore[5,1])-nose,radius/8)
        self.assertGreater(nose-fore[0,0],radius/5)
        self.assertGreater(width[3,2]-portrait.HALF_EYES['ranchu'],.8*radius)
        self.assertGreater(z[1,2]-z[0,2],radius/5)

    def test_ranchu_nose_width(self):
        """鼻瓣要延伸到瞳距的外侧五分之一，不能只在浅色贴图上显得圆。"""
        s = np.array([[.038]],'f')
        a = np.array([[4*np.pi/9]],'f')
        fore,_,width = portrait.face_coords('ranchu',s,a)
        self.assertLess(fore.item(),.025)
        self.assertGreater(width.item(),.80*portrait.HALF_EYES['ranchu'])

    def test_ranchu_crown_projection(self):
        """额冠左右两瓣要读到俯视原片，靠近原图眼睛以前就切回侧面。"""
        s = np.array([[.09,.12,.152,.17]],'f')
        angle = np.array([[-.8],[-.48],[.48],[.8]],'f')
        sheet = np.ones((720,720,4),'f')
        sheet[367:,:,:3] = 0
        base = np.zeros((len(angle),s.size,3),'f')
        for view in PORTRAITS['ranchu'].values():
            with self.subTest(image=view['image']):
                w = portrait.back('ranchu',view,sheet,s,angle,base)
                self.assertGreater(w[1:3].min(),.8)
                np.testing.assert_array_equal(w[[0,3]],0)

    def test_ranchu_individual_crowns(self):
        """同一副控制笼的两色头冠，扣掉各自的高度修正后应贴合。修正不能进入眼孔或抹去折口。"""
        name = 'ranchu'
        _,eye,radius,height = loft.FORM[name][:4]
        profile,base = loft.portrait_profile(name),loft.shoulders(name)
        s = np.linspace(.04,.21,41)
        ref = loft.portrait_heights(name,s)
        corrected = ref-loft.shoulder_basis(s)@np.asarray(profile['weights']).T
        self.assertLess(np.ptp(corrected,axis=1).mean(),radius/16)
        t = np.linspace(0,2*np.pi,65)
        lip = loft.WEN_STATIONS[0]+np.array([-.012,0,.014])
        for i in range(len(COATS[name])):
            np.testing.assert_array_equal(loft.shoulder_lift(eye+radius*np.cos(t),height+radius*np.sin(t),profile,i),0)
            extra = loft.shoulder_lift(lip,.25,profile,i)-loft.shoulder_lift(lip,.25,base,i)
            self.assertLess(np.max(abs(np.diff(extra))),.001)

    def test_ranchu_wen_maps(self):
        """顶心、斜面和两侧只留一个纹素的采样宽度。末瓣后立即起鳞，不能再留光滑的颈带。"""
        a = np.linspace(-1,1,41,dtype='f')[:,None]
        edge = loft.wen_edge(a)
        zones = wen_regions(edge+np.array([[-1,1]])/1950,a)
        np.testing.assert_array_equal(zones.pad[:,0],1)
        np.testing.assert_array_equal(zones.pad[:,1],0)
        np.testing.assert_array_equal(zones.pad+zones.scales,1)
        np.testing.assert_array_equal(zones.gloss,zones.scales)
        # 俯视图和侧照上标出的后缘必须投到同一个位置，沿体长的取色不能回折。
        for view in PORTRAITS['ranchu'].values():
            for top in (False,True):
                with self.subTest(coat=view['image'],top=top):
                    src = view['image']
                    marks = portrait.WEN_RIM[src][int(top)]
                    stations = [0,loft.FORM['ranchu'][1],loft.GILL['ranchu'],1]
                    axis = [view['outline'][0][0],view['eye'][0],view['gill'],view['outline'][-1][0]]
                    if top:
                        stations.insert(-1,.55)
                        axis = [p[0] for p in VIEWS[src][1]]
                    theta = np.arange(len(marks))[:,None]*np.pi/16
                    s = loft.wen_edge(theta)+np.linspace(-.11,.11,221)
                    x = portrait.wen_projection(view,s,theta,np.interp(s,stations,axis),stations,axis,top)
                    np.testing.assert_allclose(x[:,110],marks,atol=.001)
                    self.assertTrue((np.diff(x,axis=1)>0).all())

    def test_shoulders_follow_each_portrait(self):
        """在每条鱼自己的体长和眼线下验肩部。可见鳃缘前后都要上升，眼孔和腹线保持不动。"""
        for name in ('gold','ranchu'):
            ratio,eye,radius,height = loft.FORM[name][:4]
            axis,_,back,belly = np.asarray(loft.STATIONS[name][::-1]).T
            s = np.linspace(.20,.38,73) if name=='gold' else np.linspace(.255,.425,69)
            top = np.interp(s,axis,back)
            profile = loft.shoulders(name)
            weights = profile['weights']
            self.assertEqual(len(weights),len(COATS[name]))
            for i,(coat,fit) in enumerate(zip(COATS[name],loft.proportions(name))):
                with self.subTest(name=name,coat=coat):
                    curve = top+loft.shoulder_lift(s,top,profile,i)
                    self.assertTrue(np.all(np.diff(curve)>0))
                    np.testing.assert_array_equal(loft.shoulder_lift(axis,belly,profile,i),0)
                    t = np.linspace(0,2*np.pi,65)
                    np.testing.assert_array_equal(loft.shoulder_lift(eye+radius*np.cos(t),height+radius*np.sin(t),profile,i),0)
                    if name=='gold':
                        view = PORTRAITS[name][coat]
                        x,y,_ = np.asarray(view['outline']).T
                        length = x[-1]-x[0]
                        guide = (view['eye'][1]-np.interp(x[0]+s*length,x,y))/length
                        actual = (curve-height)*fit[1]/(1+fit[0]*ratio)
                        self.assertLess(np.max(abs(actual-guide)),radius/2)
            if name=='ranchu':
                # 两尾在额冠上不加位移，只把鳃后体高差分到肩部。
                np.testing.assert_array_equal(np.asarray(weights)[:,:2],0)
                self.assertLess(weights[0][3],0)
                self.assertGreater(weights[1][3],0)

    def test_goldfish_gloss(self):
        """同一块鱼皮跨过头部和鳞区，明亮鳞边仍能返光，但不能反出一条灯带。"""
        swatch = np.full((16,32,3),110,'f')
        swatch[:8] = 51
        swatch[:,::4] += 94
        scaled = (np.arange(32)[None,:]>=16).astype('f')
        for name in ('gold','ranchu'):
            with self.subTest(name=name):
                color,rough,shine = pigment_layer(name,swatch,scaled)
                # scaleLamp 的窄光带在粗糙度 0.72 处消失，只有亮鳞边可稍低于它。
                self.assertGreaterEqual(rough[:,:16].min(),.72)
                self.assertGreaterEqual(rough[:,17::4].min(),.72)
                self.assertGreater(rough[:,16::4].min(),.6)
                self.assertGreater(shine[12,16],shine[12,17])
                self.assertLess(shine[12,16],.25)
                self.assertGreater(color[3,16].mean(),color[3,17].mean())
                # 跨越大块色斑时，同色的边界像素和内部应有相同的反射层。
                patch = np.full_like(swatch,190)
                patch[:8] = 45
                _,r,g = pigment_layer(name,patch,scaled)
                np.testing.assert_allclose([r[8,22],g[8,22]],[r[14,22],g[14,22]])

    def test_ranchu_skin_thickness(self):
        """红色冠瓣、橙鳞、银鳞逐渐遮光。最薄处连同量化和抖动也不能进入鳍膜分支。"""
        a = np.array([[0],[np.pi/2],[np.pi]],'f')
        s = np.array([[.11,.42,.64]],'f')
        regions = wen_regions(s,a)
        skin = np.tile(np.array([[214,60,32],[222,106,18],[192,190,186]],'f'),(3,1,1))
        color,thickness = ranchu_skin(skin,skin,regions,np.cos(a))
        self.assertTrue((np.diff(thickness,axis=1)>0).all())
        self.assertLess(thickness[2,1],thickness[0,1])
        self.assertGreater(color[2,1,1],color[0,1,1])
        self.assertLess((1-thickness.min())*.12+2/255,.075)

    def test_ranchu_fin_layers(self):
        """在相同的原片覆盖率下，双尾条间膜比鳍条更透，橙色素比白膜遮光。"""
        t = np.linspace(.2,.9,16,dtype='f')[:,None]
        p = np.broadcast_to(t.T,(16,16))
        ray = np.zeros_like(p)
        ray[:,::2] = 1
        empty = np.zeros_like(t.T,bool)
        part = {'Caudal':~empty,'Pectoral':empty,'Pelvic':empty}
        def sample(swatch):
            with mock.patch.object(portrait,'membrane',return_value=(swatch,1)):
                return portrait.fins('ranchu','红白',{},None,t,p,part,ray,np.zeros_like(p))
        clear,film,_ = sample([164,164,164])
        _,orange,_ = sample([217,78,20])
        self.assertLess(film[-1,1],.60)
        self.assertLess(film[-1,1],film[0,1])
        self.assertLess(film[-1,1],film[-1,0])
        self.assertLess(film[-1,1],orange[-1,1])
        self.assertGreater(clear[-1,0].mean(),clear[-1,1].mean())

    def test_body_uv_roundtrip(self):
        b = np.linspace(-1,1,257)
        v = np.array([loft.arc_v(x) for x in b])
        self.assertTrue((np.diff(v)<0).all())
        np.testing.assert_allclose(np.cos(loft.latitude(v)),b,atol=2e-6)
        np.testing.assert_allclose(loft.latitude(-v),-loft.latitude(v))

    def test_tail_plan(self):
        """双尾在正上方也要有中线附近的长鳍条，不能铺成两条窄斜线。"""
        for name in ('gold','ranchu'):
            tips = []
            def inspect(title,rows,kind,*args,**kwargs):
                if kind==3: tips.append(np.array([v[0] for v in rows[-1]]))
            fins.spread(name,inspect,loft.body(name)[4])
            left,right = tips
            np.testing.assert_allclose(left,right*[1,-1,1])
            distance = np.abs(right[:,1])
            self.assertLess(distance[right[:,0].argmin()],distance.max()/3)
            self.assertTrue((distance>0).all())

    def test_fin_motion_uses_physical_span(self):
        """极短的前缘不能和最长鳍条同幅度地摆动，任意边上的权重差不能大于边长/展长。"""
        for name in COATS:
            def inspect(title,rows,kind,*args,**kwargs):
                if kind not in (1,2,5): return
                xyz = np.array([[v[0] for v in row] for row in rows])
                w = np.array([[v[2][2] for v in row] for row in rows])
                # 鳍基是连续折线，不能只算到最近一个离散顶点的距离。用包围盒给展长取下界。
                closest = np.clip(xyz[-1],xyz[0].min(0),xyz[0].max(0))
                span = np.linalg.norm(xyz[-1]-closest,axis=-1).max()
                with self.subTest(name=name,fin=title):
                    np.testing.assert_allclose(w[0],0,atol=1e-6)
                    self.assertAlmostEqual(w.max(),1)
                    for k in range(2):
                        steps = np.linalg.norm(np.diff(xyz,axis=k),axis=-1)
                        self.assertTrue((np.abs(np.diff(w,axis=k))*span <= steps+1e-6).all())
            fins.spread(name,inspect,loft.body(name)[4])

    def test_median_fin_winding(self):
        """细分前先查各奇鳍每格的四个角，尤其是背鳍后缘收回躯干的最后两根。"""
        for name in COATS:
            def inspect(title,rows,kind,*args,**kwargs):
                if kind not in (1,2,3): return
                grid = np.array([[v[0] for v in row] for row in rows])[:,:,[0,2]]
                for a in (0,1):
                    for b in (0,1):
                        q = np.diff(grid,axis=1)[a:a+len(rows)-1]
                        t = np.diff(grid,axis=0)[:,b:b+len(rows[0])-1]
                        winding = q[:,:,1]*t[:,:,0]-q[:,:,0]*t[:,:,1]
                        with self.subTest(name=name,fin=title,corner=(a,b)):
                            if kind==2: winding *= -1
                            self.assertTrue((winding>0).all(),np.argwhere(winding<=0))
            fins.spread(name,inspect,loft.body(name)[4])

    def test_paired_fin_winding(self):
        """胸、腹鳍不平行于侧面，在鳍基和中央鳍条组成的平面上检查每格四角。"""
        for name in COATS:
            def inspect(title,rows,kind,*args,**kwargs):
                if kind not in (4,5): return
                g = np.array([[v[0] for v in row] for row in rows])
                m = g.shape[1]//2
                normal = np.cross(g[0,-1]-g[0,0],g[-1,m]-g[0,m])
                for a in (0,1):
                    for b in (0,1):
                        q = np.diff(g,axis=1)[a:a+g.shape[0]-1]
                        t = np.diff(g,axis=0)[:,b:b+g.shape[1]-1]
                        winding = np.cross(q,t)@normal
                        with self.subTest(name=name,fin=title,corner=(a,b)):
                            self.assertTrue((winding>0).all(),np.argwhere(winding<=0))
            fins.spread(name,inspect,loft.body(name)[4])

    def test_source_inventory(self):
        root = portrait.ROOT.parent.parent
        record = json.loads((root/'sources.json').read_text('utf8'))['generated']['studioFish']
        self.assertTrue(record['model'] and record['date'] and record['license'])
        images = record['images']
        files = {path for name in COATS for path in portrait.inputs(name)}
        self.assertEqual(files,set(portrait.ROOT.glob('*.webp')))
        self.assertEqual(files,{root/p['file'] for p in images.values()})
        for key,info in images.items():
            with self.subTest(image=key):
                path = root/info['file']
                self.assertEqual(path.stem,key)
                self.assertEqual(hashlib.md5(path.read_bytes()).hexdigest(),info['md5'])
                self.assertTrue(info['prompts'] and all(info['prompts']))
                self.assertTrue(set(info['references'])<=images.keys())
                with Image.open(path) as im:
                    self.assertEqual(im.size,(info['width'],info['height']))
                    self.assertEqual(im.mode,'RGBA')
        # 每张引用图都须能追溯到本组的纯文本首稿，不允许循环或引用外部照片。
        done = set()
        while len(done)<len(images):
            more = {k for k,v in images.items() if set(v['references'])<=done}-done
            self.assertTrue(more,images.keys()-done)
            done.update(more)
        self.assertEqual({k for k,v in images.items() if not v['references']},set(VIEWS))

    def test_landmarks(self):
        for name,coats in COATS.items():
            self.assertEqual(list(PORTRAITS[name]),coats)
            for coat in coats:
                view = PORTRAITS[name][coat]
                key = view['image']
                with self.subTest(fish=key):
                    for part in FIN_BANDS[name]:
                        self.assertIn(part.rstrip('2'),view['fins'])
                    face,plan = VIEWS[key]
                    self.assertEqual(key in TAIL_SPAN,name in ('ranchu','gold'))
                    left,right,eye,lip,back,belly,width = face
                    self.assertTrue(0<right-left<width and back<eye<belly and back<lip<belly)
                    for line in (plan,view['outline']):
                        self.assertTrue(all(a[0]<b[0] for a,b in zip(line,line[1:])))
                        self.assertTrue(all(a<b for _,a,b in line))
                    # 标点必须落在同一张源图的有色像素上，防止等比换图后仍按绝对像素取样。
                    with Image.open(portrait.ROOT/(key+'-views.webp')) as im:
                        scale = im.width/720
                        marks = [(left,eye),(right,eye),((left+right)/2,lip)]
                        for x,y in marks+[(x,(lo+hi)/2) for x,lo,hi in plan[1:-1]]:
                            self.assertGreater(im.getpixel((int(x*scale),int(y*scale)))[3],220)
                    with Image.open(portrait.ROOT/(key+'.webp')) as im:
                        x,y,outer,inner = view['eye']
                        self.assertTrue(0<inner<outer)
                        pixel = im.getpixel((round(x*im.width/1344),round(y*im.width/1344)))
                        self.assertLess(max(pixel[:3]),80)
                        self.assertEqual(pixel[3],255)
        for anchors in FAR_MARKS.values():
            self.assertTrue(all(x<u and y<v for (x,y),(u,v) in zip(anchors,anchors[1:])))

    def test_sheet_projects_front_and_back_separately(self):
        # 故意把俯视染蓝、正面染红。若只把图存进素材目录，不参与烘焙，这里会立即失败。
        view = PORTRAITS['ranchu']['红白']
        sheet = np.ones((720,720,4),'f')
        sheet[:367,:,:3] = [0,0,211]
        sheet[367:,:,:3] = [221,0,0]
        s = np.array([[.008,.05,.25,.45,.8]],'f')
        angle = np.array([[-.75],[0],[.75]],'f')
        base = np.full((3,5,3),42,'f')
        top = portrait.back('ranchu',view,sheet,s,angle,base)
        face = portrait.front('ranchu',view,sheet,s,angle,base)
        np.testing.assert_allclose(top[1,2],[0,0,211],atol=.01)
        np.testing.assert_allclose(face[1,1],[221,0,0],atol=.01)
        np.testing.assert_array_equal(face[:,2:],base[:,2:])
        np.testing.assert_array_equal(top[0],base[0])

    def test_translucent_fin_edge(self):
        # 左侧为透明黑，右侧为半透明色。取二者正中不应把黑色混入鳍缘。
        src = np.array([[[0,0,0,0],[100,20,6,.5]]]*2,'f')
        c,a = portrait.lookup(src,np.array([[1.]]),np.array([[1.]]),2)
        np.testing.assert_allclose(c[0,0],[200,40,12])
        self.assertAlmostEqual(float(a[0,0]),.25)

    def test_fine_rays(self):
        # 鳍条占一个图素的三分之一。缩小后颜色不应染黑，也不能因刚好采到亮线而变得不透明。
        src = np.zeros((5,10,4),'f')
        src[:,1::3] = [120,30,12,.75]
        x,y = np.meshgrid([1.5,4.5,7.5],[1.5,2.5,3.5])
        c,a = portrait.lookup(src,x,y,10,filter_rays=True)
        np.testing.assert_allclose(c[1,1],[160,40,16])
        np.testing.assert_allclose(a,.25)


class OrnamentalTests(unittest.TestCase):
    def test_ranchu_plan_pupils(self):
        """从两侧黑瞳中央及前后分别向上发射射线。眉瓣和上眼睑都不能遮住黑瞳中段。"""
        if not (motion.STUDIO/'fish_ranchu/fish_ranchu.gltf').exists():
            self.skipTest('需要兰寿独立网格')
        doc,data,view = motion.mesh('ranchu')
        p = view('POSITION')[1].astype('d')
        part = view('_FIN')[1][:,0]
        iris = (part==6)&(view('_DETAIL')[1][:,3]>=0)
        uv = view('_EYE')[1][:,:2]
        tri = facemap.triangles(doc,data)
        skin = p[tri[(part[tri]==0).all(1)]]
        for side in (-1,1):
            eye = np.flatnonzero(iris&(side*p[:,2]>0))
            for u in (-.3,0,.3):
                with self.subTest(side=side,u=u):
                    point = p[eye[np.linalg.norm(uv[eye]-[u,0],axis=1).argmin()]]
                    # 俯视投影中，原点在三角形内时三条边与它的叉积同号。
                    v = skin-point
                    a,b,c = v[v[:,:,1].max(1)>0].transpose(1,0,2)
                    def cross(q,r): return q[:,0]*r[:,2]-q[:,2]*r[:,0]
                    weights = np.stack([cross(b,c),cross(c,a),cross(a,b)])
                    inside = (weights.min(0)>=0)|(weights.max(0)<=0)
                    depth = (weights*np.stack([a[:,1],b[:,1],c[:,1]])).sum(0)
                    self.assertFalse((inside&(depth*weights.sum(0)>0)).any())

    def test_mesh_and_paint_agree_on_bands(self):
        for name,bands in FIN_BANDS.items():
            with self.subTest(name=name):
                _,p,part,_ = fin_rays(name,np.zeros((272,1760),'f'))
                edge = -1
                for title,(start,span,count) in bands.items():
                    self.assertTrue(edge<start<start+span<=1 and count>1)
                    edge = start+span
                    lo,hi = np.rint(16+1728*np.array([start,edge])).astype(int)
                    self.assertTrue(part[title][0,lo:hi+1].all())
                    np.testing.assert_allclose(p[0,[lo,hi]],[0,1],atol=1/(1728*span))

    def test_rebind_only_fin_u(self):
        # 只有同一种体表投影才能单独更新鳍区。每片取根、中、梢三个点，另含鱼身与眼。
        parts = [(0,0),(1,0),(2,0),(3,-1),(3,1),(4,-1),(4,1),(5,-1),(5,1),(6,0)]
        kind,side = np.repeat(parts,3,axis=0).T
        uv = np.tile([[.1,.3],[.3,.7],[.9,.9]],(len(parts),1)).astype('<f4')
        old = uv.copy()
        fields = {'TEXCOORD_0':uv,'_FIN':kind[:,None],'_PIV':np.stack([kind,side],axis=1)}
        doc = {'nodes':[{'extras':{'coats':COATS['gold']}}]}
        with mock.patch.object(motion,'mesh',return_value=(doc,None,lambda key:(None,fields[key]))):
            with self.assertRaisesRegex(ValueError,'旧版等角度'): build.rebind_fins('gold')
            np.testing.assert_array_equal(uv,old)
            doc['nodes'][0]['extras']['portrait'] = True
            doc['nodes'][0]['extras']['shoulders'] = loft.shoulders('gold')
            doc['nodes'][0]['extras']['proportions'] = loft.proportions('gold')
            doc['nodes'][0]['extras']['proportions'][2][3] += .1
            with self.assertRaisesRegex(ValueError,'体形'): build.rebind_fins('gold')
            np.testing.assert_array_equal(uv,old)
            doc['nodes'][0]['extras']['proportions'] = loft.proportions('gold')
            doc['nodes'][0]['extras']['shoulders']['weights'][0][1] += .01
            with self.assertRaisesRegex(ValueError,'体形'): build.rebind_fins('gold')
            doc['nodes'][0]['extras']['shoulders'] = loft.shoulders('gold')
            build.rebind_fins('gold')
            np.testing.assert_array_equal(uv[:,1],old[:,1])
            np.testing.assert_array_equal(uv[(kind==0)|(kind==6)],old[(kind==0)|(kind==6)])
            for sign in (-1,1):
                start,span = fin_band('gold','Caudal',sign)
                actual = uv[(kind==3)&(side==sign),0]
                np.testing.assert_allclose((4096*actual-32.5)/3456,start+span*np.array([0,.25,1]),atol=1e-6)
            bound = uv.copy()
            build.rebind_fins('gold')
            np.testing.assert_array_equal(uv,bound)
            uv[kind==1,0] = .3
            with self.assertRaisesRegex(ValueError,'Dorsal'): build.rebind_fins('gold')

    def atlas(self,name):
        path = motion.STUDIO/f'fish_{name}'/'alb.webp'
        if not path.exists(): self.skipTest(f'需要 {name} 独立图集')
        with Image.open(path) as image:
            return np.asarray(image)

    def test_distinct_koi(self):
        rgb = self.atlas('koi')
        colors = []
        for i in range(4):
            x, y = i%2*2048, i//2*1024
            r,g,b = rgb[y+130:y+623:3,x+100:x+1870:4,:3].astype('i2').transpose(2,0,1)
            red = (r>95)&(r-g>65)&(r-b>55)
            ink = (r<64)&(g<70)&(b<77)
            if i==3:
                # 丹顶的红只在额上，不能拿全白鱼通过。
                self.assertTrue(red[:,:100].any())
                self.assertFalse(red[:,125:].any())
                continue
            self.assertTrue(red.any())
            # 比较同一尾两侧相同纬度的主斑，不把鳞片噪声当花纹。
            dye = red.astype(int)+2*ink
            self.assertGreater((dye[:75]!=dye[::-1][:75]).mean(),.12)
            colors.append(red|ink)
        # 在同一张红白底上只加墨斑时，红白斑仍有九成以上落在三色的着色区。
        for three in colors[1:]:
            self.assertLess(three[colors[0]].mean(),.88)
        # 红白留白，大正几道墨筋，昭和两侧胸鳍根均有大片墨色。
        for sign in (-1,1):
            start,span = fin_band('koi','Pectoral',sign)
            u = 16+round(start*1728)
            def dark(x,y):
                area = rgb[764+y:840+y,u+x:u+x+round(span*1728),:3]
                return (area.max(-1)<92).mean()
            self.assertLess(dark(0,0),dark(2048,0))
            self.assertLess(dark(2048,0),dark(0,1024))

    def test_grass_fan(self):
        # 在靠近鳍根和展开处横切，扇面变宽时点数应增加。把等距纹理硬拉到扇面上会得到近似等量的线。
        start,span = fin_band('guppy','Caudal',1)
        x = 16+round(start*1728)
        fan = self.atlas('guppy')[764:1012,x:x+round(1728*span),:3]
        edges = np.count_nonzero(np.diff(fan.max(-1)<80,axis=1),axis=1)
        self.assertGreater(edges[62:93].mean(),0)
        self.assertGreater(edges[186:217].mean(),1.5*edges[62:93].mean())

    def test_independent_fins(self):
        for name in COATS:
            with self.subTest(name=name):
                if not (motion.STUDIO/f'fish_{name}'/f'fish_{name}.gltf').exists():
                    self.skipTest(f'需要 {name} 独立网格')
                spans = bands(name)
                self.assertEqual({k for k,_ in spans},set(range(2 if name=='ranchu' else 1,6)))
                for a,(lo,hi) in spans.items():
                    self.assertLess(lo,hi)
                    for b,(left,right) in spans.items():
                        if a>=b: continue
                        independent = (a[0]==3 and name in ('gold','ranchu')) or (a[0]==4 and name=='koi')
                        if a[0]==b[0] and not independent:
                            np.testing.assert_allclose([lo,hi],[left,right],atol=1e-6)
                        else:
                            self.assertTrue(hi<left or right<lo, f'{name} 的鳍 {a} 和 {b} 共用了花纹')
