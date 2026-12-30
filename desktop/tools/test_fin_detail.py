"""鱼鳍图集的细线、透光和 UV 对应。原片取样和分叉测试不依赖本机导出资产。"""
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
    import common
    import facemap
    import fin_detail
    import motion
    import wild
    import ornamental_maps
    from specimen_form import subdivided_rays
    from specimen_maps import Specimen, cardinal_film
    from specimen_points import ANGEL_SAIL, ANGEL_THREAD, CLOWN_BANDS, CLOWN_RAYS, PLATES


class FinDetail(unittest.TestCase):
    def setUp(self):
        self.p = np.linspace(0,1,1401,dtype='f')[None,:]
        self.t = np.array([.18,.54,.73,.93,.985,1.],dtype='f')[:,None]

    def peaks(self,v):
        # 不数两侧压边的长条。判断同一扇面从根到梢能辨认出来的独立峰，而非只比较颜色方差。
        return np.count_nonzero((v[1:-1]>v[:-2])&(v[1:-1]>=v[2:])&(v[1:-1]>.35))

    def test_forks(self):
        levels = lambda rays: [self.peaks(v) for v in rays.shaft]
        tail = fin_detail.fan(self.p,self.t,17,'Caudal')
        self.assertEqual(levels(tail)[0],15)
        self.assertGreater(levels(tail)[2],levels(tail)[0]*2)
        self.assertGreater(levels(tail)[3],levels(tail)[2])
        chest = fin_detail.fan(self.p,self.t,9,'Pectoral')
        self.assertEqual(levels(chest)[3],2*levels(chest)[0])
        hard = fin_detail.specimen('mandarin','Dorsal',self.p,self.t)
        self.assertEqual(levels(hard),[4]*len(self.t))
        soft = fin_detail.specimen('mandarin','Dorsal2',self.p,self.t)
        self.assertGreater(levels(soft)[3],levels(soft)[0])
        narrow = fin_detail.specimen('tanichthys','Caudal',self.p,self.t)
        self.assertEqual(levels(narrow)[3],2*levels(narrow)[0])

    def test_all_wild_bands(self):
        self.assertEqual(set(wild.SPECIES),set(fin_detail.BUNDLES))
        for key in wild.SPECIES:
            for part,(_,span) in wild.segments(key).items():
                with self.subTest(species=key,part=part):
                    px = np.linspace(0,1,round(span*1728),dtype='f')[None,:]
                    result = fin_detail.specimen(key,part,px,self.t)
                    for channel in result:
                        self.assertEqual(channel.shape,(len(self.t),px.size))
                        self.assertEqual(channel.dtype,np.float32)
                        self.assertTrue(np.isfinite(channel).all())
                    self.assertTrue(np.all((result.edge>=0)&(result.edge<=1)))
                    if fin_detail.count(key,part)<=1:
                        self.assertFalse(result.shaft.any())
                        self.assertTrue((result.edge==1).all())

    def test_edge_and_coverage(self):
        profile = fin_detail.fan(self.p,self.t,21,'Caudal')
        self.assertTrue(np.all(profile.edge[:3]==1))
        self.assertGreater(np.ptp(profile.edge[-1]),.1)
        self.assertGreater(profile.edge[-2][profile.shaft[-2]>.67].mean(),
                           profile.edge[-2][profile.shaft[-2]<.05].mean())
        empty = np.zeros_like(self.p,bool)
        part = {'Caudal':~empty,'Pectoral':empty,'Pelvic':empty}
        # 用平色片检验刻纹。透空处没有鳍，骨条也不得在原图外补出悬空的白点。
        alpha = np.full_like(profile.shaft,.5)
        alpha[:,:50] = 0
        film = np.full((*alpha.shape,3),135,'f')
        film,opacity = ornamental_maps.fine_fins('ranchu',self.t,part,profile,film,alpha,np.zeros_like(alpha))
        self.assertTrue(np.all(opacity[:,:50]==0))
        at = 2
        core = profile.gleam[at]>.68
        groove = profile.groove[at]>.55
        self.assertGreater(film[at,core].mean(),film[at,groove].mean())
        self.assertGreater(opacity[at,core].mean(),opacity[at,groove].mean())

    def test_fin_normal_isolation(self):
        # 跨整张图集求梯度，会把第一行鳍的高度烙到鱼皮末行以及虹膜首列。
        back = np.zeros((6,10),'f')
        fins = np.ones((4,7),'f')
        fins[:,3] = 2
        with mock.patch.multiple(ornamental_maps,H=10,W=10):
            atlas = np.asarray(ornamental_maps.atlas_normal(back,fins))
        self.assertTrue((atlas[:6]==[128,128,255]).all())
        self.assertTrue((atlas[6:,7:]==[128,128,255]).all())
        self.assertLess(atlas[7,2,0],128)
        self.assertGreater(atlas[7,4,0],128)

    @unittest.skipIf(common.cv2 is None,'原生鱼贴图烘焙需要 OpenCV')
    def test_transparent_film_keeps_pigment(self):
        p,t = np.meshgrid(np.linspace(0,1,320,dtype='f'),np.linspace(0,1,100,dtype='f'))
        rays = fin_detail.specimen('cardinal','Caudal',p,t)
        # 红色鳞片只在根部。相间亮点模拟膜上的颗粒，镂空区不得被旁边的鳍条填满。
        grain = 2*(np.indices(p.shape).sum(0)%2)-1
        base = np.repeat((160+grain*40)[...,None],3,axis=-1).astype('f')
        base[:15] = [210,30,8]
        alpha = np.ones_like(p)
        alpha[:,-12:] = 0
        rgb,cover,_,height = cardinal_film(base,alpha*.45,base,grain,alpha,rays,t)
        np.testing.assert_array_equal(rgb[:15],base[:15])
        self.assertFalse(cover[:,-12:].any())
        self.assertLess(np.std(height),np.std(grain))
        core,gap = (rays.axis>.62)&(t>.4),(rays.axis<.03)&(t>.4)
        self.assertGreater(cover[core].mean(),cover[gap].mean())
        self.assertLess(rgb[core].mean(),rgb[gap].mean())

    def test_clown_trace(self):
        self.assertEqual(set(CLOWN_BANDS),set(CLOWN_RAYS))
        last = 0
        for part,(start,span) in CLOWN_BANDS.items():
            self.assertGreaterEqual(start-last,32)
            last = start+span
            rays = np.array(CLOWN_RAYS[part])
            self.assertTrue((np.linalg.norm(rays[:,:2]-rays[:,2:],axis=1)>0).all())
            self.assertTrue(((rays>=0)&(rays<=[720,540,720,540])).all())
        self.assertLessEqual(last,3520-32)

    @unittest.skipUnless((motion.STUDIO/'fish_clown/fish_clown.gltf').exists(),'本机没有导出小丑鱼')
    def test_clown_real_uv(self):
        # 旧模型把五片鳍都铺满整行，纹理分格后仍搭配旧模型会出现横向串色。
        view = motion.mesh('clown')[2]
        u = view('TEXCOORD_0')[1][:,0]*4096-.5
        parts = view('_FIN')[1][:,0]
        for kind,title in enumerate(('Dorsal','Anal','Caudal','Pectoral','Pelvic'),1):
            selected = u[parts==kind]
            start,span = CLOWN_BANDS[title]
            np.testing.assert_allclose([selected.min(),selected.max()],[start,start+span],atol=.01,rtol=0)

    @unittest.skipUnless((motion.STUDIO/'fish_angelfish/fish_angelfish.gltf').exists(),'本机没有导出神仙鱼')
    def test_angel_streamers(self):
        doc,data,v = motion.mesh('angelfish')
        tri = facemap.triangles(doc,data)
        u,t = (v('TEXCOORD_0')[1]*[4096,2048]-.5).T
        tail = v('_FIN')[1][:,0]==3
        pivot = v('_PIV')[1][:,1]
        start,span = wild.segments('angelfish')['Caudal']
        p = ((u-32)/3456-start)/span
        for side in (-1,1):
            strand = tail&(side*pivot>0)&(t>2024.01)
            self.assertTrue((np.minimum(p[strand],1-p[strand])<.023).all())
            for upper in (True,False):
                # 每一面各有两根丝，接缝两侧的顶点属于同一个三角面，不能单独漂着。
                hit = strand&((p<.5)==upper)
                self.assertTrue(hit.any())
                self.assertAlmostEqual(t[hit].max(),2024+ANGEL_THREAD,places=2)
                self.assertTrue(np.any(hit[tri].any(1)&(t[tri]<=2024.01).any(1)))

    def test_angel_spine_gaps(self):
        # 取侧片上三处短棘与相邻后缘的截线。即使没有导出模型，烘焙时也不能用补边填平棘间的水隙。
        sample = Specimen('angelfish')
        for part,x,y in [('Dorsal',243,286),('Dorsal',272,268),('Anal',375,700)]:
            with self.subTest(part=part,y=y):
                left,base,width,height = ANGEL_SAIL[part]
                p,t = np.meshgrid((np.arange(x,x+16,dtype='f')-left)/width,
                                  (np.arange(y-5,y+6,dtype='f')-base)/height)
                color,_,_ = sample.membrane(part,p,t)
                line = color[5,:,3]
                self.assertGreater(line[:4].max(),155)
                self.assertLess(line[6],10)
                self.assertGreater(line[8:].max(),155)

    @unittest.skipUnless((motion.STUDIO/'fish_angelfish/fish_angelfish.gltf').exists(),'本机没有导出神仙鱼')
    def test_angel_sail_landmarks(self):
        # 不从同一份控制笼读取期望值。标尺是侧片宽 720 时的第一根短棘、峰顶和分叉的两个末端。
        doc,data,v = motion.mesh('angelfish')
        pos = v('POSITION')[1]
        part,_,angle = v('_FIN')[1].T
        pivot = v('_PIV')[1][:,[0,2]]
        xy = [57,431]+([.5,0]-pos[:,:2])*(465/doc['nodes'][0]['extras']['sl'])
        triangles = facemap.triangles(doc,data)
        for k,marks in ((1,[(220,296),(548,76)]),(2,[(560,879),(568,842)])):
            with self.subTest(part=k):
                take = part==k
                for end in marks:
                    self.assertLess(np.linalg.norm(xy[take]-end,axis=1).min(),4)
                # 臀鳍收拢的转角符号与背鳍相反。检查实际导出的三角面和枢轴，连最末的短棘一起测。
                i,j,l = triangles[take[triangles[:,0]]].T
                tip = np.argmax(abs(pos[:,1])*take)
                def area(x,y):
                    return (x[j]-x[i])*(y[l]-y[i])-(x[l]-x[i])*(y[j]-y[i])
                rest = area(*pos[:,:2].T)
                x,y = (pos[:,:2]-pivot).T
                for f in (.25,.5,.75,1):
                    c,s = np.cos(f*angle),np.sin(f*angle)
                    u,w = pivot[:,0]+c*x-s*y,pivot[:,1]+s*x+c*y
                    self.assertLess(u[tip],pos[tip,0])
                    self.assertTrue((area(u,w)*rest>0).all())

    @unittest.skipUnless(all((motion.STUDIO/'fish_angelfish'/f).exists() for f in ('color.png','fish_angelfish.gltf')),
                         '本机没有神仙鱼的烘焙图和对应模型')
    def test_angel_pelvic(self):
        # 旧版根梢只用同一条白色渐变。薄扇上应有深色筋、浅蓝棱和透光差，不能一直宽到末端。
        start,span = wild.segments('angelfish')['Pelvic']
        with Image.open(motion.STUDIO/'fish_angelfish/color.png') as image:
            row = np.asarray(image,dtype='i2')[1598,round(16+1728*start):round(16+1728*(start+span))]
        self.assertGreater(np.ptp(row[:,:3].mean(1)),100)
        self.assertGreater(np.max(row[:,2]-row[:,0]),20)
        self.assertGreater(np.ptp(row[:,3]),45)
        _,_,v = motion.mesh('angelfish')
        kind = v('_FIN')[1][:,0]
        side = np.sign(v('_PIV')[1][:,1])
        t = (v('TEXCOORD_0')[1][:,1]*2048-1528.5)/496
        ends = []
        for sign in (-1,1):
            ok = (kind==5)&(side==sign)
            tip = v('POSITION')[1][ok&(t>.999),:2]
            root = v('POSITION')[1][ok&(t<.002),:2]
            self.assertLess(np.linalg.norm(np.ptp(tip,axis=0)),.08*np.linalg.norm(np.ptp(root,axis=0)))
            ends.append(tip.mean(0))
        self.assertGreater(np.linalg.norm(ends[0]-ends[1]),.05)

    def angel_sail_rim(self,doc,data,v,points):
        # 正投影时鳍梢不再占图集最后一行。所有 UV 都要投回对应顶点，背鳍上的每对相邻标点还必须共用外边。
        scale = 465/doc['nodes'][0]['extras']['sl']
        part = v('_FIN')[1][:,0]
        pos = v('POSITION')[1]
        tri = facemap.triangles(doc,data)
        for k,title in ((1,'Dorsal'),(2,'Anal')):
            use = part==k
            u,t = (v('TEXCOORD_0')[1][use]*[4096,2048]-.5).T
            a,w = wild.segments('angelfish')[title]
            left,base,width,height = ANGEL_SAIL[title]
            uv = np.c_[left+width*((u-32)/3456-a)/w,base+height*(t-1528)/496]
            observed = [57,431]+([.5,0]-pos[use,:2])*scale
            np.testing.assert_allclose(observed,uv,rtol=0,atol=.01)
        # 焊回 UV 拆点，再按三角面邻接关系找外轮廓。
        idx = tri[part[tri[:,0]]==1]
        verts,faces = np.unique(pos[idx].reshape(-1,3),axis=0,return_inverse=True)
        faces = faces.reshape(-1,3)
        edges = np.vstack([faces[:,[0,1]],faces[:,[1,2]],faces[:,[2,0]]])
        edges,count = np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
        borders = set(map(tuple,edges[count==1]))
        xy = [57,431]+([.5,0]-verts[:,:2])*scale
        ids = np.linalg.norm(points[:,None]-xy[None],axis=2).argmin(1)
        self.assertEqual(len(set(ids)),len(points))
        self.assertTrue(all(tuple(sorted(edge)) in borders for edge in zip(ids,ids[1:])))
        return xy[ids]

    @unittest.skipUnless(all((motion.STUDIO/f'fish_{k}/fish_{k}.gltf').exists() for k in ('angelfish','mandarin')),
                         '本机缺少神仙鱼或青麒麟的导出模型')
    def test_baked_dorsal_matches_export(self):
        # 用 glTF 背鳍外沿反推原图。在尖棘上按控制笼直接插值，会把一条橙线拉到蓝斑里。
        for key in ('mandarin','angelfish'):
            with self.subTest(key=key):
                doc,data,v = motion.mesh(key)
                points = subdivided_rays(key,'Dorsal')[:,2:]
                if key=='angelfish':
                    observed = self.angel_sail_rim(doc,data,v,points)
                else:
                    outline = PLATES[key]['outline']
                    scale = (outline[-1][0]-outline[0][0])/doc['nodes'][0]['extras']['sl']
                    a,w = wild.segments(key)['Dorsal']
                    u,t = (v('TEXCOORD_0')[1]*[4096,2048]-.5).T
                    p = ((u-32)/3456-a)/w
                    rim = (v('_FIN')[1][:,0]==1)&(t>2023.99)&(p>=-.00001)&(p<=1.00001)
                    observed = np.array([outline[0][0],np.mean(outline[0][1:])])+([.5,0]-v('POSITION')[1][rim,:2])*scale
                    observed = observed[p[rim].argsort()]
                self.assertEqual(len(observed),len(points))
                # 以原图标点的半个像素为取整范围。
                np.testing.assert_allclose(observed,points,rtol=0,atol=.5)


if __name__=='__main__':
    unittest.main()
