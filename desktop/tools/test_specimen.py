"""独立鱼的多视角原图、鳍条投影和实际导出网格。源图与鳍条检查在干净工作区也能运行。"""
import ast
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

SRC = Path(__file__).resolve().parents[1]/'scripts/fish'
with mock.patch.object(sys,'path',[str(SRC),*sys.path]):
    import facemap
    import motion
    import wild
    from specimen_points import PLATES, LIMITS, keys, sources
    from specimen_form import fin_rays, pearl_pelvic
    from specimen_maps import LIPS, Specimen as Skin, crystal, gold_film


class Specimen(unittest.TestCase):
    def test_tail_samples_use_the_first_body_tile(self):
        """单倍和高体图集取同一侧尾柄，不能沿用上一版鱼的像素坐标。"""
        for name,scale in [('cardinal',1),('angelfish',2)]:
            with self.subTest(name=name):
                w,h = 4096,1024*scale*((len(wild.SPECIES[name]['coats'])+1)//2)
                index = wild.atlas_index(name,(w,h))
                self.assertEqual(index['size'],[w,h])
                self.assertEqual(index['rects']['body'],[24,16*scale,1950,720*scale])
                with self.assertRaisesRegex(ValueError,'尺寸'):
                    wild.atlas_index(name,(w,h+1))

    def test_published_plates_match_the_tail_checker(self):
        seen = 0
        for name in ('cardinal','angelfish'):
            folder = motion.STUDIO/f'fish_{name}'
            if not (folder/'alb.webp').is_file(): continue
            seen += 1
            with self.subTest(name=name), Image.open(folder/'alb.webp') as color, Image.open(folder/'orm.jpg') as material:
                self.assertEqual(color.size,material.size)
                self.assertTrue((folder/'atlas.json').is_file())
                index = json.loads((folder/'atlas.json').read_text('utf8'))
                self.assertEqual(index,wild.atlas_index(name,color.size))
        if not seen: self.skipTest('本机没有导出尾柄检查用的独立图集')

    def test_source_inventory(self):
        record = json.loads((SRC/'sources.json').read_text('utf8'))['generated']['studioSpecimens']
        self.assertTrue(record['model'] and record['date'] and record['license'])
        names = {*wild.SPECIES,'clown'}
        self.assertEqual({key for name in names for key in keys(name)},set(PLATES))
        self.assertEqual(set(PLATES),set(LIMITS))
        files = {SRC/f for name in names for f in sources(name)}
        self.assertEqual(files,set((SRC/'refs/specimens').glob('*.webp')))
        images = record['images']
        self.assertEqual(files,{SRC/p['file'] for p in images.values()})
        for key,item in images.items():
            with self.subTest(image=key):
                picture = SRC/item['file']
                self.assertEqual(picture.stem,key)
                name,role = key.rsplit('-',1)
                self.assertIn(role,('side','views','skin'))
                self.assertEqual(item['references'],[] if role=='side' else [name+'-side'])
                self.assertTrue(item['prompts'] and all(item['prompts']))
                self.assertEqual(hashlib.md5(picture.read_bytes()).hexdigest(),item['md5'])
                with Image.open(picture) as src:
                    self.assertEqual(src.size,(item['width'],item['height']))
                    self.assertEqual(src.mode,'RGBA')

    def test_stations(self):
        for name,view in PLATES.items():
            with self.subTest(name=name):
                x,hi,lo = np.array(view['outline']).T
                u,_,radius = np.array(view['top']).T
                self.assertTrue((np.diff(x)>0).all() and (np.diff(u)>0).all())
                self.assertTrue((hi<lo).all() and (radius>0).all())
                eye,_,outer,inner = view['eye']
                self.assertTrue(x[0]<eye<view['gill']<x[-1]<LIMITS[name][1])
                self.assertTrue(0<inner<outer)
                self.assertTrue(0<view['front'][2]*2<LIMITS[name][0])

    def test_cheek_has_no_horizontal_cut(self):
        # 正面照片要让开实体唇。角度从鳃盖中线的两侧趋近时，鱼皮颜色应当连续。
        src = Skin('btang')
        view = PLATES['btang']
        x0 = view['outline'][0][0]
        length = view['outline'][-1][0]-x0
        eye,_,radius,_ = view['eye']
        angles = np.pi/2+np.array([[-1e-6],[1e-6]])
        rows = src.skin(np.linspace(.012,.08,39)[None],angles,
                        ((eye-x0)/length,0,radius/length),(view['gill']-x0)/length)
        np.testing.assert_allclose(rows[0],rows[1],atol=.05,rtol=0)

    def test_neon_band_covers_blue_and_teal(self):
        """蓝带前段偏蓝、后段偏青绿，都要算晶层。红腹、褐背和银腹不能混进来。"""
        band = np.array([[66,125,190],[56,130,202],[48,107,120],[31,88,98],[36,94,97]],'f')
        self.assertGreater(crystal(band).min(),.9)
        skin = np.array([[170,25,8],[74,58,36],[190,168,160],[210,206,204],[20,16,14]],'f')
        self.assertEqual(crystal(skin).max(),0)

    def test_published_neon_band_is_unbroken(self):
        """着色器只按反光层认蓝带。眼后到尾柄前，两侧每一列都要连着，别处留在 0.18 以下。"""
        folder = motion.STUDIO/'fish_cardinal'
        if not (folder/'orm.jpg').is_file(): self.skipTest('本机没有宝莲灯的独立图集')
        with Image.open(folder/'orm.jpg') as im: silver = np.asarray(im.convert('RGB'))[16:736,24:1974,2]/255
        for half in (silver[:360],silver[360:]):
            strip = half[:,int(.26*1950):int(.80*1950)]
            self.assertGreater((strip>.7).sum(0).min(),20)
        self.assertLess(((silver>.18)&(silver<.55)).mean(),.03)

    def test_published_snouts_have_no_backdrop_tint(self):
        """原图背景的蓝灰色不能渗进嘴缝边。比较吻端与稍后皮肤的蓝减红，混入背景的旧图为 11 到 45。"""
        for name,k in (('rummy',1),('harlequin',1),('tanichthys',1),('bitterling',2)):
            path = motion.STUDIO/f'fish_{name}'/'alb.webp'
            if not path.is_file(): continue
            with Image.open(path) as im: skin = np.asarray(im.convert('RGB'),'f')[16+20*k:16+700*k]
            tip,face = (skin[:,a:b].mean((0,1)) for a,b in ((26,38),(90,110)))
            with self.subTest(name): self.assertLess((tip[2]-tip[0])-(face[2]-face[0]),5)

    def test_published_reef_lips_match_the_skin(self):
        """海水鱼的唇色与稍后的皮肤相接，不留原图背景。旧图的平均差雀鲷 20.7、蓝吊 12.2，青麒麟唇上有亮到 229 的白圈。"""
        for name,limit in (('chromis',8),('btang',8),('mandarin',None)):
            path = motion.STUDIO/f'fish_{name}'/'alb.webp'
            if not path.is_file(): continue
            with Image.open(path) as im: skin = np.asarray(im.convert('RGB'),'f')[56:1416]
            tip,face = skin[:,26:32].mean(1),skin[:,60:80].mean(1)
            with self.subTest(name):
                if limit: self.assertLess(np.abs(tip-face).mean(),limit)
                else: self.assertLess(tip.mean(1).max(),195)

    def test_published_ornamental_faces(self):
        """锦鲤下颌不发蓝，墨琉金嘴边没有白斑，神仙鱼的唇接得上皮肤。坏版本依次为 +0.7 和 +4.0、145、30.1。"""
        def cell(name,c=0,rows=1024):
            path = motion.STUDIO/f'fish_{name}'/'alb.webp'
            if not path.is_file(): self.skipTest(f'本机没有 {name} 的独立图集')
            with Image.open(path) as im: a = np.asarray(im.convert('RGB'),'f')
            return a[c//2*rows:(c//2+1)*rows,c%2*2048:(c%2+1)*2048]
        for c in (0,3):
            koi = cell('koi',c)
            chin = np.r_[koi[16:90,204:524],koi[662:736,204:524]]
            with self.subTest('koi',coat=c): self.assertLess((chin[...,2]-chin[...,0]).mean(),-10)
        self.assertLess(np.percentile(cell('gold',5)[16:736,24:214].mean(-1),99),110)
        lip = cell('angelfish',rows=2048)[56:1416]
        self.assertLess(np.abs(lip[:,26:32].mean(1)-lip[:,60:80].mean(1)).mean(),16)

    def test_lip_rings_follow_the_mesh(self):
        """吻端颗粒按唇环的真实位置取样，三圈的尺寸要和建模脚本一致。"""
        text = (SRC/'tropical_studio.py').read_text('utf8')
        start = text.index('    mouth = [')+12
        self.assertEqual(ast.literal_eval(text[start:text.index(')]',start)+2])[:3],LIPS)

    def test_pearl_feelers(self):
        """两根腹丝同处起、弧长不同，逐段收尖。两条对角线都要能剖开弯处的薄膜。"""
        axis = PLATES['pearl']['outline']
        scale = axis[-1][0]-axis[0][0]
        base = (sum(axis[0][1:])/2-346)/scale
        for side,tip in ((-1,434),(1,525)):
            t,points = pearl_pelvic(side,base)
            x,z = points.mean(axis=1).T
            self.assertAlmostEqual(z[0],base)
            np.testing.assert_allclose(scale*x[[0,-1]]+axis[0][0],[174,tip])
            width = np.linalg.norm(points[:,0]-points[:,-1],axis=1)
            self.assertTrue((np.diff(width)<0).all())
            self.assertTrue((np.diff(t)>0).all())
            np.testing.assert_allclose(t[[0,-1]],[0,1])
            for a in (0,1):
                for b in (0,1):
                    u = np.diff(points,axis=1)[a:a+len(t)-1]
                    v = np.diff(points,axis=0)[:,b:b+points.shape[1]-1]
                    self.assertTrue((u[...,1]*v[...,0]>u[...,0]*v[...,1]).all())

    def test_panda_whiskers(self):
        """六条须的根随下颌张合，各自向前、向下和向外扫，不收成同一束。"""
        groups = []
        def receive(title,rings,kind,*args):
            self.assertEqual(kind,0)
            points = np.array([[v[0] for v in ring] for ring in rings])
            jaw = np.array([[v[2][0] for v in ring] for ring in rings])
            self.assertTrue((jaw==jaw[0,0]).all() and jaw[0,0]>0)
            center = points.mean(axis=1)
            self.assertTrue((np.diff(center[:,2])<0).all())
            self.assertTrue((np.diff(abs(center[:,1]))>0).all())
            groups.append(center)
        wild.whiskers(receive,1,dict(stations=[(0,.036,.041,-.038)]))
        self.assertEqual(len(groups),6)
        right = np.array(groups[3:])
        np.testing.assert_allclose(groups[:3],right*[1,-1,1])
        self.assertGreater(right[0,-1,0],.5)
        self.assertLess(right[2,-1,0],right[1,-1,0])
        self.assertEqual(np.argmin(right[:,-1,2]),1)

    def test_median_fin_leading_edge(self):
        # 扇心投影曾把朝前的第一根带到中段，侧面会露出竖切面。
        for key,view in PLATES.items():
            if key in ('angelfish','clown'): continue
            for part in ('Dorsal','Anal','Dorsal2'):
                if part not in view['fins']: continue
                with self.subTest(key=key,part=part):
                    root = view['fins'][part][0]
                    leading = np.asarray(root).flat[0]
                    rays = fin_rays(key,part)
                    self.assertAlmostEqual(rays[0,0],leading)
                    self.assertTrue((np.diff(rays[:,0])>0).all())

    def test_mandarin_near_pelvic(self):
        # 底图上前方的第二枚蓝尖来自对侧腹鳍，贴到近侧会在正面露出四个尖。
        rays = fin_rays('mandarin','Pelvic')
        self.assertGreaterEqual(rays[:,2].min(),170)
        self.assertGreaterEqual(rays[:,3].max(),472)

    def test_tang_sail_coverage(self):
        # 背鳍向后斜，棘间有连续金黄薄膜。原片外的空水和镂空不能被加强色素填实。
        rays = fin_rays('ytang','Dorsal')
        self.assertTrue((rays[:,2]>rays[:,0]).all())
        t,x = np.mgrid[0:1:32j,0:1:48j].astype('f')
        alpha = np.clip((x-.2)*3,0,1)
        rgb = np.broadcast_to(np.array([240,198,9],'f'),(*t.shape,3))
        surface,_,height = gold_film(rgb,alpha,t)
        self.assertTrue((surface[...,3]<=alpha*255).all())
        self.assertTrue((surface[...,3]>=alpha*200).all())
        np.testing.assert_allclose(height[alpha>.5],0,atol=1e-4)

    def test_rays_have_consistent_winding(self):
        def cross(a,b):
            return a[:,0]*b[:,1]-a[:,1]*b[:,0]
        for name,view in PLATES.items():
            if name=='clown': continue
            base = 'bitterling' if name=='bitterling-hen' else name
            threads = {'Pelvic'} if name in ('pearl','angelfish') else set()
            self.assertEqual(set(wild.segments(base))-threads,set(view['fins']))
            for part in view['fins']:
                with self.subTest(name=name,part=part):
                    # 两种对角线都能剖分。避免细分时出现根梢调头或末梢跨过前一根的四边形。
                    rays = fin_rays(name,part)
                    start,end = rays[:,:2],rays[:,2:]
                    direction = end-start
                    areas = np.concatenate([cross(np.diff(edge,axis=0),d)
                                            for edge in (start,end) for d in (direction[:-1],direction[1:])])
                    self.assertGreater(areas.min()*areas.max(),0)
                    if part=='Caudal':
                        stem = view['outline'][-1][0]
                        # 尾柄处的张角标记不能被当成短鳍条，首末根都要伸进后半叶。
                        reach = end[:,0]-stem
                        self.assertTrue((reach[[0,-1]]>reach.max()/2).all())

    @unittest.skipUnless((motion.STUDIO/'fish_angelfish').is_dir(),'本机没有神仙鱼模型')
    def test_matching_tail_diagonals(self):
        """神仙鱼的两层薄膜柔波幅度大，必须沿同一条对角线切分，避免转弯时交叉。"""
        doc,data,view = motion.mesh('angelfish')
        faces = facemap.triangles(doc,data)
        tail = faces[view('_FIN')[1][faces[:,0],0]==3]
        side = np.sign(view('_PIV')[1][tail[:,0],1])
        uv = view('TEXCOORD_0')[1]
        def projected(sign):
            # 两面各自细分出的 UV 可能差几位尾数。按小于相邻鳍条间距的格子配对。
            faces = tail[side==sign]
            corners = uv[faces.reshape(-1)]
            cells = np.rint(corners*1000).astype(int)
            rows = np.sort((cells[:,0]*2000+cells[:,1]).reshape(-1,3),axis=1)
            return rows[np.lexsort(rows.T)]
        self.assertGreater(len(tail),0)
        np.testing.assert_array_equal(projected(1),projected(-1))

    def test_barbels_between_lips_and_water(self):
        """重排后的须只在身体两侧，不能把整条鱼的点都标成口须，或在重排索引时漏掉一侧。"""
        checked = []
        for name in ('panda','koi'):
            if not (motion.STUDIO/f'fish_{name}').is_dir(): continue
            with self.subTest(name=name):
                doc,_,view = motion.mesh(name)
                xyz = view('POSITION')[1]
                mask = np.zeros(len(xyz),dtype=bool)
                for a,b in doc['nodes'][0]['extras']['swim']['barbels']:
                    self.assertTrue(0<=a<b<=len(xyz))
                    mask[a:b] = True
                self.assertTrue(mask.any())
                self.assertTrue((view('_FIN')[1][mask,0]==0).all())
                self.assertTrue((xyz[mask,0]>.4).all())
                self.assertTrue((abs(xyz[mask,2])>.01).all())
                self.assertLess(xyz[mask,2].min(),-.03)
                self.assertGreater(xyz[mask,2].max(),.03)
                checked.append(name)
        if not checked: self.skipTest('本机没有口须模型')

    @unittest.skipUnless(motion.STUDIO.is_dir(),'本机没有导出模型')
    def test_closed_published_body(self):
        checked = []
        # 小丑鱼、三角灯都曾在尾骨减面后出现一条边连四个面。
        for name in (*wild.SPECIES,'clown'):
            if not (motion.STUDIO/f'fish_{name}').exists(): continue
            with self.subTest(name=name):
                doc,data,view = motion.mesh(name)
                faces = facemap.triangles(doc,data)
                kind = view('_FIN')[1][:,0]
                faces = faces[(kind[faces]==0).all(1)]
                self.assertGreater(len(faces),0)
                # 把 UV 腹缝的重复点焊回原位。每条边都应有恰好两个相邻面。
                _,weld = np.unique(view('POSITION')[1],axis=0,return_inverse=True)
                tri = weld[faces]
                edges = np.concatenate([tri[:,[i,(i+1)%3]] for i in range(3)])
                _,count = np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
                self.assertTrue((count==2).all())
                checked.append(name)
        if not checked: self.skipTest('本机没有原生鱼模型')


if __name__=='__main__':
    unittest.main()
