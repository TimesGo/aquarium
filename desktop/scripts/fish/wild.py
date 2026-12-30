"""十二种原生鱼的独立模型参数。实拍网格提供截面约束，同尾多角度图标定背腹、眼位、体宽与鳍条。
measure(name) 由 wild_maps.py 调用（要读图集），量好的结果存成 form.json，Blender 里的 tropical_studio.py 只读这份结果。
单位都是体长（SL），s 从吻到尾柄末，z 以吻端为 0，y 为半宽。"""
import json
from math import cos, pi
from pathlib import Path
import numpy as np
from specimen_points import PLATES

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT/'desktop/public/assets/models'
BUILD = ROOT/'.tmp/fish/build'

# coats 花色名；gill 鳃盖后缘的纵站；eye 眼心 (s,z)、半径，None 取旧模型实测；wide 半宽倍率，按 (s, 倍率) 折线；
# keel 截面最宽处的偏移（正 = 腹侧宽）；tilt 把旧图里低头或翘尾的鱼拉平；swim 步频、摆幅、波长。
# warp 旧图纵向比例不对时的重映射 (旧 s, 新 s)；box 侧视查找表的范围，鳍特别长的鱼放大。
# tall 图集加高一倍（高身或大鱼）。纵横坐标按旧模型侧视图读数，吻端归零由 measure() 处理。
SPECIES = {
    'cardinal':dict(coats=['一','二','三','四'], gill=.236, keel=.05, swim=(4.2,.6,1)),
    'angelfish':dict(coats=['标准四带','宽后带','宽中带','细中带','带间短纹'], gill=.315, stump=.003, box=(-.05,-1.15,1.5,1.0), warp=[(-.1,-.1),(0,0),(.277,.212),(.42,.365),(.62,.60),(1,1),(1.6,1.6)], tall=True, swim=(2.6,.45,1.1), rest=.25),
    'bitterling':dict(coats=['雄鱼','雌鱼'], gill=.225, wide=[(0,1),(.3,1.15),(.7,1.15),(1,1)], keel=.10, tall=True, swim=(3.2,.6,1), meta=dict(hens=1)),
    'panda':dict(coats=['淡杏圆尾','砂金透鳍','绯肩宽带','银身垂斑','蜜色楔尾','粉砂黑帆'], gill=.262, keel=.12, flat=.16, sink=.956, spread=.61, lip=-.026, gap=.20, **{'from':.050}, chin=[(0,.004),(.022,-.026),(.06,-.042),(.10,-.050)], line={'top':[(0,.003),(.02,.015),(.05,.026),(.10,.028),(.15,.022),(.21,.010),(.30,0)]}, swim=(3.4,.5,1)),
    'pearl':dict(coats=['折带','宽锯齿','细断带'], gill=.235, wide=[(0,1),(.3,1.1),(.7,1.15),(1,1)], keel=.05, tall=True, sink=.924, lip=.006, round=1.18, mouthY=.88, swim=(2.6,.45,1.1)),
    'tanichthys':dict(coats=['金线','银线'], **{'from':.032}, gill=.205, tilt=.115, keel=.04, swim=(4,.6,1)),
    'harlequin':dict(coats=['橙','铜'], **{'from':.040}, gill=.225, eye=(None,None,.045), wide=[(0,1),(.3,1.12),(.7,1.12),(1,1)], keel=.06, swim=(4,.6,1)),
    'rummy':dict(coats=['深红','绯红'], **{'from':.036}, gill=.235, tilt=.032, keel=.04, swim=(4.2,.6,1)),
    'chromis':dict(coats=['碧蓝','青绿'], gill=.345, sink=.935, wide=[(0,1.05),(.3,1.12),(.7,1.12),(1,1)], keel=.08, tall=True, swim=(4,.6,1.04)),
    'ytang':dict(coats=['柠黄','金黄'], gill=.272, sink=.958, spread=.50, to=.985, wide=[(0,1),(.3,1.05),(1,1)], tall=True, swim=(4.2,.5,1.15)),
    'btang':dict(coats=['宝蓝','靛蓝'], gill=.285, sink=.937, to=.985, wide=[(0,1),(.3,1.08),(1,1)], tall=True, swim=(4.6,.5,1.13)),
    'mandarin':dict(coats=['交叉尾纹','回钩纹'], gill=.300, sink=.935, flat=.10, tall=True, swim=(3.15,.55,.91)),
}
# 神仙鱼的实测截面和眼位。每个截面依次为纵站、半宽、背线、腹线。
MESH = {
    'angelfish':dict(eye=(.209,.022,.056),
        outline=[(1,.0010,.094,-.096),(.955,.0065,.097,-.098),(.899,.026,.138,-.145),(.805,.043,.25,-.335),(.672,.059,.354,-.477),(.54,.077,.371,-.43),
            (.444,.083,.332,-.382),(.394,.085,.314,-.376),(.359,.086,.296,-.364),(.322,.083,.275,-.339),(.266,.079,.240,-.292),(.209,.073,.196,-.234),
            (.15,.063,.142,-.18),(.088,.049,.084,-.120),(.064,.042,.057,-.088),(.03,.029,.030,-.042),(0,.018,.012,-.018)]),
}
# 各鳍在图集里占的横向区段（起点、宽度）。胸、腹鳍左右共用。
FINS = {'Caudal':(0,.33), 'Dorsal':(.345,.25), 'Anal':(.61,.16), 'Pectoral':(.785,.115), 'Pelvic':(.915,.08)}
SPLIT = {'Caudal':(0,.30), 'Dorsal':(.315,.20), 'Dorsal2':(.53,.13), 'Anal':(.675,.12), 'Pectoral':(.81,.08), 'Pelvic':(.905,.09)}
SMALL = {'Caudal':(0,.33), 'Dorsal':(.345,.20), 'Adipose':(.56,.05), 'Anal':(.625,.14), 'Pectoral':(.78,.12), 'Pelvic':(.915,.08)}
KIND = {'Dorsal':1, 'Adipose':1, 'Anal':2, 'Caudal':3, 'Pectoral':4, 'Pelvic':5}


def atlas_index(name, size):
    """成品与尾柄检查共用第一格的躯干区，按实际花色数和高体倍率校验。"""
    species = SPECIES[name]
    k = 2 if species.get('tall') else 1
    n = len(species['coats'])
    expected = 2048*min(n,2), 1024*k*((n+1)//2)
    if tuple(size)!=expected:
        raise ValueError(f'{name} 的图集尺寸为 {size}，按花色与体高应为 {expected}')
    return dict(size=list(size),rects=dict(body=[24,16*k,1950,720*k]))


def segments(name):
    extra = PLATES[name]['fins']
    return SPLIT if 'Dorsal2' in extra else SMALL if 'Adipose' in extra else FINS


def form(name):
    return json.loads((BUILD/name/'form.json').read_text('utf8'))


def shape(name, s, b):
    """截面修正系数。椭圆截面乘上它就是体侧轮廓，网格、眼眶和图集共用。"""
    C = SPECIES[name]
    k = max(0,min(1,(s-.02)/.10,(.99-s)/.18))
    w = 1-k*C.get('keel',0)*b
    if 'flat' in C and b<0: w *= 1+k*C['flat']*b*b           # 腹面平、两侧下角方，底栖鱼用
    return w


def whiskers(patch, sl, F):
    """熊猫鼠口角三对须。短须前探，中央一对下垂，外侧一对扫向两旁。"""
    from math import sin
    _,w,_,low = F['stations'][-1]
    # 起点、离中线的半宽比例、长、纵向弯曲和向外张开的距离。根埋进下颌，整根跟随同一开口角。
    arms = ((.021,.38,.065,-.049,.032),(.027,.60,.115,-.011,.045),(.038,.74,.101,.027,.063))
    for side in (-1,1):
        for i,(start,width,length,reach,splay) in enumerate(arms):
            rings = []
            for t in (0,.09,.21,.37,.56,.75,.9,1):
                radius = (.0051+.0012*(i==1))*(1-.933*t**1.22)
                x = start+reach*(.5*t+.5*t*t)+.006*sin(pi*t)
                y = width*w+splay*(1.28*t-.28*t*t)
                z = low*.40-length*t
                row = []
                for j in range(8):
                    a = j*pi/4
                    at = (.5-sl*(x+radius*cos(a)),side*sl*(y+radius*sin(a)),sl*z)
                    row.append((at,(3496+8*(j%2),1560+400*t),(.74,0,0,0,0,0,0,0)))
                rings.append(row)
            patch(f'Barbel {side} {i}',rings,0,(0,0,0),True,side<0,1)


# ---------------------------------------------------------------- 读旧模型
class Legacy:
    """Phase 4 模型：网格、图集和“侧视位置 → 图集坐标”的查找表。"""
    def __init__(self, name):
        from PIL import Image
        d = OUT/f'fish_{name}'
        g = json.loads((d/f'fish_{name}.gltf').read_text('utf8'))
        blob = (d/g['buffers'][0]['uri']).read_bytes()
        width = {'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4}
        def read(i):
            a = g['accessors'][i]; v = g['bufferViews'][a['bufferView']]; n = width[a['type']]
            dt = np.dtype({5126:'<f4',5123:'<u2',5125:'<u4'}[a['componentType']])
            return np.frombuffer(blob,dt,a['count']*n,v.get('byteOffset',0)+a.get('byteOffset',0)).reshape(-1,n)
        p = g['meshes'][0]['primitives'][0]
        at = {k:read(i) for k,i in p['attributes'].items()}
        self.meta = next(o['extras'] for o in g['nodes']+g['meshes'] if 'sl' in o.get('extras',{}))
        self.sl = self.meta['sl']
        P = at['POSITION']
        self.s,self.z,self.y = (.5-P[:,0])/self.sl,P[:,1]/self.sl,-P[:,2]/self.sl
        self.uv,self.part = at['TEXCOORD_0'],np.rint(at['_FIN'][:,0]).astype(int)
        self.tri = read(p['indices']).reshape(-1,3).astype(int)
        self.alb,self.nor,self.orm = [np.asarray(Image.open(d/f).convert(m),'f') for f,m in (('alb.webp','RGBA'),('nor.jpg','RGB'),('orm.jpg','RGB'))]
        self.h,self.w = self.nor.shape[:2]

    def table(self, tri, x, y, values, size, box):
        """把三角面光栅化到 (x, y) 平面，返回逐格插值后的 values 和掩膜。box = (x0,y0,x1,y1)"""
        H,W = size; x0,y0,x1,y1 = box
        px,py = (x-x0)/(x1-x0)*W-.5,(y-y0)/(y1-y0)*H-.5
        out,ok = np.zeros((H,W,values.shape[1]),'f'),np.zeros((H,W),bool)
        for a,b,c in tri:
            X,Y = px[[a,b,c]],py[[a,b,c]]
            i0,i1 = max(0,int(np.ceil(X.min()-.01))),min(W-1,int(X.max()+.01)); j0,j1 = max(0,int(np.ceil(Y.min()-.01))),min(H-1,int(Y.max()+.01))
            if i1<i0 or j1<j0: continue
            d = (Y[1]-Y[2])*(X[0]-X[2])+(X[2]-X[1])*(Y[0]-Y[2])
            if abs(d)<1e-9: continue
            i,j = np.meshgrid(np.arange(i0,i1+1),np.arange(j0,j1+1))
            u = ((Y[1]-Y[2])*(i-X[2])+(X[2]-X[1])*(j-Y[2]))/d; v = ((Y[2]-Y[0])*(i-X[2])+(X[0]-X[2])*(j-Y[2]))/d; w = 1-u-v
            m = (u>=-.01)&(v>=-.01)&(w>=-.01)
            val = u[m,None]*values[a]+v[m,None]*values[b]+w[m,None]*values[c]
            out[j[m],i[m]] = val; ok[j[m],i[m]] = True
        return out,ok

    def trunk(self, t):
        """躯干主体。口须等小件和躯干同属一个部位，侧视查表时会盖在下巴上，这里只留最大的连通块。"""
        if hasattr(self,'_trunk'): return self._trunk
        _,weld = np.unique(np.round(np.c_[self.s,self.y,self.z],5),axis=0,return_inverse=True); weld = weld.ravel()
        tag = np.arange(weld.max()+1); w = weld[t]
        while True:
            low = tag[w].min(1); new = tag.copy()
            for k in range(3): np.minimum.at(new,w[:,k],low)
            new = new[new]
            if (new==tag).all(): break
            tag = new
        ids,count = np.unique(tag[w[:,0]],return_counts=True); self._trunk = t[tag[w[:,0]]==ids[count.argmax()]]
        return self._trunk

    def tris(self, part, side=0):
        t = self.tri[self.part[self.tri[:,0]]==part]
        if not part: t = self.trunk(t)
        if side: t = t[side*self.y[t].mean(1)>0]
        return t


def smooth(y, n):
    k = np.hanning(2*n+3)[1:-1]; k /= k.sum()
    return np.convolve(np.pad(y,n,mode='edge'),k,'valid')


# ---------------------------------------------------------------- 量形
RES = 900                                                             # 侧视查找表每个体长的格数
BOX = (-.05,-.80,1.45,.65)


def measure(name):
    C,L = SPECIES[name],Legacy(name)
    box = C.get('box',BOX); x0,y0,x1,y1 = box; size = (int((y1-y0)*RES),int((x1-x0)*RES))
    height = y0+(np.arange(size[0])+.5)/RES
    if 'warp' in C: L.s = np.interp(L.s,*np.array(C['warp']).T)
    tilt = C.get('tilt',0)                                            # 旧图里鱼身的俯仰，转印前先拉平
    L.z = L.z+tilt*L.s
    body = L.tris(0)
    _,m = L.table(body,L.s,L.z,L.uv,size,box)
    grid = np.linspace(.004,.985,220)
    top,low,half = [np.empty(220) for _ in range(3)]
    near = L.part==0
    for k,s in enumerate(grid):
        col = m[:,int((s-x0)*RES)]; r = np.flatnonzero(col)
        top[k],low[k] = height[r[-1]],height[r[0]]
        half[k] = np.abs(L.y[near&(np.abs(L.s-s)<.016)]).max()
    for a,p in (C.get('line') or {}).items():                         # 背、腹线的局部修正 (s, 增量)
        v = np.interp(grid,*np.array(p).T); (top if a=='top' else low)[:] += v
    top,low,half = [smooth(v,n) for v,n in ((top,4),(low,4),(half,8))]
    if 'chin' in C:                                                    # 吻端腹线，避开口须
        c = np.array(C['chin']); m2 = grid<c[-1][0]; low[m2] = np.interp(grid[m2],*c.T)
    if 'half' in C: half = np.interp(grid,*np.array(C['half']).T)
    half *= np.interp(grid,*np.array(C.get('wide',[(0,1)])).T)
    drop = (top[2]+low[2])/2                                          # 吻端移到 z=0，口裂与下颌铰点在这条轴上
    top,low = top-drop,low-drop
    e = L.part==6; e &= L.y>0
    es,ez = (L.s[e].max()+L.s[e].min())/2,(L.z[e].max()+L.z[e].min())/2-drop
    er = L.meta['eye'][0]/L.sl
    es,ez,er = [v if u is None else u for u,v in zip(C.get('eye',(None,)*3),(es,ez,er))]
    if es<.13:                                                        # 吻短的鱼，眼前按椭圆收圆，免得吻端细成一截圆鼻头
        k = np.clip(1-grid/es,0,1); half = np.maximum(half,np.interp(es,grid,half)*C.get('snout',.88)*np.sqrt(1-k*k)*(grid<es))
    was = lambda s: [float(np.interp(s,grid,v)) for v in (half,top,low)]
    at,old,new = was,[es,ez],MESH.get(name)
    if new:
        o = np.array(new['outline'][::-1]); curve = [smooth(np.interp(grid,o[:,0],o[:,k]),6) for k in (1,2,3)]
        at = lambda s: [float(np.interp(s,grid,v)) for v in curve]; es,ez,er = new['eye']
    from specimen_form import fit, refit_fins
    at,(es,ez,er),g = fit(name,grid,at,(es,ez,er),C['gill'],shape)
    row = [.99,.94,.84,.72,.58,.46]
    row += [min(.36,(.46+g+.02)/2) if g<.33 else (.46+g+.02)/2,g+.02,g+.007,g-.002,g-.015]
    up = C.get('lid',1.9)
    a = max(es+1.12*er,min(es+up*er,g-.030)); f = max(.030,es-1.42*er)
    row += [a,es+(a-es)*.56,es,es-(es-f)*.62,f,max(.022,f-.45*er if f>.05 else f-.007)]
    x = row[-1]                                                       # 长吻另加几站，免得眼前直接拉到唇边
    more = max(0,round((x-.022)/.026)); row += [x+(.022-x)*(k+1)/more for k in range(more)]
    stations = [[s,*at(s)] for s in row]
    stations[0][1] = C.get('stump',.002)                                             # 尾骨封口收扁
    stations[1][1] = max(stations[1][1],.014)
    # 眼眶开口：上下各让出 1.2 个眼半径以上的列
    def clear(j):                                                     # 该列在眼睑前后三站都离眼心够远
        for r in stations[12:15]:
            z = (r[2]+r[3]+(r[2]-r[3])*cos(j*pi/10))/2
            if np.hypot(r[0]-es,z-ez)<1.2*er or (z>ez)!=(j<mid): return False
        return True
    h,l = at(es)[1:]; mid = np.arccos(np.clip((2*ez-h-l)/(h-l),-1,1))*10/pi
    c0 = max([j for j in range(1,9) if j<mid and clear(j)] or [1]); c1 = min([j for j in range(2,10) if j>mid and clear(j)] or [9])
    stations[-1][1] = at(row[-1]+.009)[0]*.985                        # 建模时口角一侧往后弯 .009，半宽取弯过去的那一处
    snout = stations[-1]
    mouth = dict(y=C.get('mouthY',.93)*snout[1]/.035, z=C.get('mouthZ',.94)*(snout[2]-snout[3])/2/.035, at=(snout[2]+snout[3])/2*C.get('mouthAt',.5), x=C.get('mouthX',1))
    L.profile = grid,top,low
    out = dict(ratio=1/L.sl,eye=[es,ez,er],columns=[c0,c1],stations=stations,mouth=mouth,
               fins={},gill=g,drop=drop,tilt=tilt,look=dict(eye=old))
    refit_fins(name,out,at)
    # 按图集区段排布，原图标点的书写次序不影响网格顶点编号。
    out['fins'] = {k:out['fins'][k] for k in segments(name)}
    out = json.loads(json.dumps(out,default=float))
    d = BUILD/name; d.mkdir(parents=True,exist_ok=True); file = d/'form.json'; text = json.dumps(out,ensure_ascii=False,indent=1)
    if not file.exists() or file.read_text('utf8')!=text: file.write_text(text,'utf8')   # 内容没变就不动时间戳，网格不必重建
    return out,L
