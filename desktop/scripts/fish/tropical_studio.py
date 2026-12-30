"""共用眼眶、口腔与鳃盖拓扑的独立控制笼。Blender -b -P tropical_studio.py -- 物种 输出.blend"""
import sys
from pathlib import Path
from math import pi, cos, sin, exp, hypot

sys.path.insert(0,str(Path(__file__).resolve().parent))
import studio_mesh
import orbit
import ornamental
import loft
import wild
from eyemap import pear
from specimen_form import angel_pelvic, pearl_pelvic
from specimen_points import ANGEL_ANAL_TIPS, ANGEL_SAIL, ANGEL_THREAD, FIN_ROWS, LIMITS, PLATES

species,output = sys.argv[sys.argv.index('--')+1:]
source = Path(output).resolve()
if source.exists(): raise FileExistsError(source)
ornament = species in ornamental.COATS
native = wild.form(species) if species in wild.SPECIES else None       # 十二种原生鱼：体形与鳍条由 wild_maps.py 先从实拍模型量好
if not ornament and not native: raise ValueError(species)
dst = Path(__file__).resolve().parents[2]/'public/assets/models/studio'/('fish_'+species)
scene,skin,glass = studio_mesh.setup(dst,species)
parts = []
if ornament:
    ratio,eye,rad,height,c0,c1,freq,amp,wave = ornamental.FORM[species]
    sl = 1/ratio
if native:
    sl = 1/native['ratio']
    (eye,height,rad),(c0,c1) = native['eye'],native['columns']
    cut = wild.SPECIES[species]
    outline = [(sin(j*pi/10),cos(j*pi/10)) for j in range(11)]
    outline[-1] = (0,-1)
    outline += [(-y,z) for y,z in outline[-2:0:-1]]
def X(s): return .5-s*sl

def angel_streamers(rows):
    """将侧图方尾之后的长度留给两根丝。共用最后一排边上的点，避免摆尾时脱开。"""
    plate = PLATES['angelfish']
    end = LIMITS['angelfish'][1]
    membrane = max(x for x,_ in plate['fins']['Caudal'])
    fraction = (end-membrane)/(end-plate['outline'][-1][0])
    stem = X(1)
    # 将原有全长中属于尾丝的部分让出来。普通鳍条和色斑仍在膜面内对应，鳍基与躯干不挪。
    for row in rows:
        for j,((x,y,z),uv,weight) in enumerate(row):
            row[j] = ((x+max(0,stem-x)*fraction,y,z),uv,weight)
        # 两角各留一小段生长边，原本整格的宽度会将细丝拉成三角形。
        for a,b,at,f in ((0,1,1,.24),(-1,-2,-1,.16)):
            left,right = row[a],row[b]
            row.insert(at,tuple(tuple(u+(v-u)*f for u,v in zip(c,d)) for c,d in zip(left,right)))
    strips = []
    for index,sign,end,rise in ((0,1,-.5,.024),(len(rows[-1])-2,-1,-.492,.034)):
        pair = rows[-1][index:index+2]
        x,y,z = [(a+b)*.5 for a,b in zip(pair[0][0],pair[1][0])]
        strip = []
        for t in (.13,.40,.74,1):
            half = sl*.0039*(1-.72*t)
            cx = x+(end-x)*t
            cz = z+sign*sl*(rise*t+.0028*sin(pi*t))
            section = []
            for d,(_,uv,weight) in zip((half,-half),pair):
                point = (cx+sign*.31*d,y,cz+d)
                section.append((point,(uv[0],uv[1]+ANGEL_THREAD*t),weight))
            strip.append(section)
        strips.append((index,strip))
    return strips


def angel_anal_tips(rows):
    """两根长棘分别从原片的分叉处伸出，各自沿用臀鳍末排边上的关节权重。"""
    plate = PLATES['angelfish']['outline']
    nose,upper,lower = plate[0]
    scale = sl/(plate[-1][0]-nose)
    strips = []
    for index,u,v in ANGEL_ANAL_TIPS:
        pair = rows[-1][index:index+2]
        x,y,z = [(a+b)*.5 for a,b in zip(pair[0][0],pair[1][0])]
        dx = .5-(u-nose)*scale-x
        dz = ((upper+lower)*.5-v)*scale-z
        length = hypot(dx,dz)
        strip = []
        for t in (.12,.39,.74,1):
            bow = sl*.004*sin(pi*t)
            half = sl*(.0048-.0037*t)
            section = []
            for d,(_,uv,weight) in zip((half,-half),pair):
                offset = (d+bow)/length
                point = (x+dx*t-dz*offset,y,z+dz*t+dx*offset)
                section.append((point,uv,weight))
            strip.append(section)
        strips.append((index,strip))
    return strips


def patch(title,rows,kind,pivot,loop=False,flip=False,levels=2):
    strips = ()
    if species=='angelfish':
        if kind==3: strips = angel_streamers(rows)
        if kind==2: strips = angel_anal_tips(rows)
    n = len(rows[0])
    pts = sum(rows,[])
    faces = []
    for j in range(len(rows)-1):
        for i in range(n if loop else n-1):
            a,b = j*n+i,j*n+(i+1)%n
            faces.append([a,b,b+n,a+n])
    for i,strip in strips:
        a = (len(rows)-1)*n+i
        for pair in strip:
            b = len(pts)
            faces.append([a,a+1,b+1,b])
            pts.extend(pair)
            a = b
    if kind==0:
        faces.extend([list(range(n-1,-1,-1)),list(range(len(pts)-n,len(pts)))])
    sail = species=='angelfish' and kind in (1,2)
    if sail:
        # 曲面按鳍条铺网，纹理按侧片坐标投影。短棘铺满整格会让相邻长棘的细纹在缩小时糊掉。
        part = 'Dorsal' if kind==1 else 'Anal'
        start,span = wild.segments(species)[part]
        left,base,width,height = ANGEL_SAIL[part]
        plate = PLATES[species]['outline']
        nose,upper,lower = plate[0]
        scale = (plate[-1][0]-nose)/sl
        for j,(point,_,weight) in enumerate(pts):
            x,_,z = point
            p = (nose+(.5-x)*scale-left)/width
            t = ((upper+lower)*.5-z*scale-base)/height
            pts[j] = (point,(32+3456*(start+span*p),1528+496*t),weight)
    studio_mesh.grid(scene,skin,glass,parts,outline,title,pts,faces,n,kind,pivot,False,levels,flip,
                     smooth_uv=sail,keep_corners=species=='pearl' and kind==5)

if ornament:
    outline,pts,faces,borders,skull,eye_uv = loft.body(species)
else:
    stations = native['stations']
    pts,faces = [],[]
    n = len(outline)
    # 吻端外唇折回内唇、硬腭与咽部，牙床位于同一闭合曲面。
    mouth = [(.017,.035,.037,-.033,.013),(.004,.034,.031,-.008,.018),(0,.030,.023,.008,.015),
             (.003,.027,.016,.010,.015),(.011,.026,.018,.006,.012),(.029,.024,.021,-.002,.007),
             (.049,.021,.024,-.004,.003),(.066,.014,.019,.001,0)]
    # 中轴伸进两侧鳍叶，背腹肩部提前收束，封口藏在两叶之间。
    M = len(stations)                                                      # 长吻的鱼在眼前多几站，前 17 站的次序不变
    k = native['mouth']
    gap = cut.get('gap',.34)                                          # 小嘴平时合着，口裂只留一线，内腔随之压扁
    rings = []
    for i,(s,w,h,l,d) in enumerate(mouth):
        m,r = (h+l)/2*(1,.7,.3,.3,.3,.5,.8,1)[i]+cut.get('lip',0)*(0,.4,1,1,1,1,.6,0)[i],(h-l)/2*(1,cut.get('round',1.36 if eye>.13 else 1.18),gap,gap,gap,.6,.6,.6)[i]
        rings.append((s*k['x'],w*k['y']*(1,.91,.76,.70,.66,.76,.76,.76)[i],(m+r)*k['z']+k['at'],(m-r)*k['z']+k['at'],d*k['x']))
    mouth = rings
    top,base = stations[0][2:]
    fork = (1.01,.0003,top-(top-base)*.14,base+(top-base)*.14)
    for i,(s,w,h,l,sweep) in enumerate([(*p,0) for p in [fork]+stations]+mouth,-1):
        for j,(a,b) in enumerate(outline):
            x = X(s+sweep*a*a)
            if i<2: x += sl*(.032,.024,.008)[i+1]*b*b
            y = a*w
            z = (h+l+(h-l)*b)*.5
            if i<M:
                y *= wild.shape(species,s,b)
                if i>14: x -= sl*(.0045 if i==15 else .009)*max(0,min(1,(.055-s)/.033))*a*a   # 口角比吻尖靠后，最前几站依次跟着弯，口周不折出一圈棱
                # 鳃缝只在体侧中段凹下去，贴着实拍上的鳃盖弧往腹侧收向吻端，不绕身一圈
                flank = max(0,1-((b-cut.get('gillAt',.0))/.62)**2)**1.5
                if i==8: y *= 1-.055*flank
                if 5<=i<=11: x += sl*cut.get('arc',.05)*max(0,-(b-.25))**2*abs(a)*(.3,.75,1,1,1,1,.35)[i-5]
            # 鳃下缘向吻端收，鳃裂深处不动。
            g = max(0,1-1.6*b*b)*abs(a)
            if 7<=i<=10: x += sl*g*b*.009
            lift = g*{9:1,10:.8,11:.24}.get(i,0)
            slit = g*{8:1,9:.35}.get(i,0)
            jaw = max(0,min(1,(x-.455)/.026))*max(0,min(1,.11-1.9*b))
            u = 48+3900*s if i<M else (93,63,48,38,30,22,16,10)[i-M]
            pts.append(((x,sl*y,sl*z),(u,752+(j if j<=10 else j-n)*72),
                        (jaw,lift,0,-1 if i>=M+3 else 1,slit,0,0,0)))
    for j in range(len(stations)+len(mouth)):
        for i in range(n):
            if 12<=j<16 and (c0<=i<c1 or n-c1<=i<n-c0): continue
            a,b = j*n+i,j*n+(i+1)%n
            faces.append([a,b,b+n,a+n])
    for j in range(n//2): faces.append(list(dict.fromkeys((j,j+1,(-j-1)%n,(-j)%n))))
    faces.append(list(range(len(pts)-n,len(pts))))
    # 颅面：各站的半宽、背线、腹线沿体轴连成光滑曲面，截面按高度取轮廓半宽。眼眶各环逐点落在这张面上。
    _s = [p[0] for p in stations]
    wide,back,belly = [orbit.spline(_s,[p[k] for p in stations]) for k in (1,2,3)]
    half = orbit.spline([b for a,b in outline[:11]],[a for a,b in outline[:11]])
    column = orbit.spline([b for a,b in outline[:11]],range(11))
    def section(x,z):
        s = (.5-x)/sl
        h,l = back(s),belly(s)
        return s,max(-1,min(1,(2*z/sl-h-l)/(h-l)))
    def skull(x,z):
        s,b = section(x,z)
        w = max(0,half(b))*wide(s)
        w *= wild.shape(species,s,b)
        return sl*w
    border = [(i,c0) for i in range(11,15)]+[(15,j) for j in range(c0,c1)]
    border += [(i,c1) for i in range(15,11,-1)]+[(11,j) for j in range(c1,c0,-1)]
    borders = {side:[(i+1)*n+(side*j)%n for i,j in border] for side in (-1,1)}
    def eye_uv(x,z,side):
        s,b = section(x,z)
        return 48+3900*s,752+side*72*column(b)

n = len(outline)
socket = orbit.Socket(skull,X(eye),sl*height,sl*rad)
for side in (-1,1):
    outer = borders[side]
    # 皮肤从开口边界沿颅面收到眼睑，只在最后一小段折成薄唇；眶底是虹膜后面的浅封底，不再伸向口腔。
    # 口角前下方的边界点带下颌权重，沿辐条向眼睑递减，张口时皮肤连续拉开。
    jaw = [pts[k][2][0] for k in outer]
    for ring in socket.skin([(pts[k][0][0],abs(pts[k][0][1]),pts[k][0][2]) for k in outer],side):
        inner = []
        for (p,t),w in zip(ring,jaw):
            inner.append(len(pts))
            pts.append((p,eye_uv(p[0],p[2],side),(w*t,0,0,1,0,0,0,0)))
        faces.extend([[outer[j-1],outer[j],inner[j],inner[j-1]] for j in range(len(outer))])
        outer = inner
    faces.append(inner)
    # 虹膜略收在薄唇后面，角膜是连续曲率的穹顶，两者与眼睑同随颅面的弧度。瞳孔朝吻端略尖。
    # 小眼的角膜在眶缘处收陡，避免贴着眼睑内坡。
    cornea = orbit.CLEAR_DOME
    iris = orbit.IRIS
    if native:
        # 原生鱼的正面瞳距以眼睑平面外 0.135 个眼半径标定，外围收回薄唇下。
        iris = [(1.05,-.22),(1,-.14),(.90,-.055),(.72,.036),(.57,.083),(.46,.10),(.38,.12),(.28,.13),(.06,.135)]
        if species=='angelfish': cornea = orbit.cornea(.393,2.3)
    if species=='ranchu':
        # 兰寿从背面能看见瞳孔。让虹膜随眼球拱起，周缘仍折在眼睑下，角膜在外侧保持连续的弧度。
        iris = [(1.05,-.34),(1,-.18),(.90,-.048),(.72,.095),(.57,.202),(.46,.277),(.38,.327),(.28,.372),(.06,.425)]
        cornea = [(1,-.045),(.93,.041),(.80,.173),(.62,.330),(.46,.450),(.27,.540),(.08,.591)]
    elif species=='gold':
        # 中心圆润，靠瞳孔边缘收陡，高光随视角滑过角膜而非贴在眼眶上。
        cornea = [(1,-.045),(.93,.014),(.80,.094),(.62,.21),(.46,.392),(.27,.553),(.08,.612)]
        # 斜视时角膜后方仍有眼球体积。外圈折入眼睑，避免从眉弓穿出一条黑弧。
        iris = [(1.05,-.34),(1,-.18),(.90,-.056),(.72,.053),(.57,.12),(.46,.13),(.38,.113),(.28,.105),(.06,.1)]
    for name,rings in [('Iris',iris),('Cornea',cornea)]:
        rows = []
        for r,d in rings:
            row = []
            for j in range(48):
                c,sn = cos(j*pi/24),sin(j*pi/24)
                k = r*pear(c,sn,r) if name=='Iris' else r
                u,v = k*c,k*sn
                row.append((socket.at(u,v,d,side),(3808+228.57*u,1776-228.57*v),
                            (-1 if name=='Cornea' else 0,0,0,0,0,u,v,max(.01,1-k*k)**.5)))
            rows.append(row)
        # 虹膜是近平盘、角膜是光滑穹顶。两眼原先每圈 24 段细分两级共 2 万面，占全鱼四成；第 38 批降为一级（每圈 48 段），4K 特写瞳孔缘与角膜外廓露出折角。
        # 第 39 批每圈 48 段细分一级（96 段，与两级细分同样圆），径向不加密，两眼约 1 万面。
        patch(name+str(side),rows,6,socket.at(0,0,0,side),True,side>0,1)
used = sorted(set(k for f in faces for k in f))
index = {k:i for i,k in enumerate(used)}
studio_mesh.grid(scene,skin,glass,parts,outline,'Body and buccal cavity',[pts[k] for k in used],
                 [[index[k] for k in f] for f in faces],n,0,(0,0,0),True,2,False)

if species=='ranchu':
    # 仅在额冠和颊垫上细分出软组织的分瓣，眼睑、口腔和鳃缝不受位移影响。
    ornamental.wen(parts[-1][0],sl)
if species=='koi':
    ornamental.barbels(patch,sl)
if species=='panda':
    wild.whiskers(patch,sl,native)


if ornament:
    from fins import spread
    spread(species,patch,skull)
else:
    # 每根鳍条由基部和外缘两个标点定义，鳍膜沿展向弯曲。
    def fin(title,kind,rays,side=0):
        rows = []
        start,span = wild.segments(species)[title]
        if species=='pearl' and kind==5:
            # 俯视时两根腹须分居两侧。截面略拱，避免转身时整条变成一片平色。
            times,sections = pearl_pelvic(side,sum(q[1] for q in rays)/len(rays))
            for t,line in zip(times,sections):
                row = []
                for j,(s,z) in enumerate(line):
                    a = j/(len(line)-1)
                    y = side*(.022+.105*t+.023*sin(pi*t)+.0026*(1-t)*sin(pi*a))
                    point = (X(s),sl*y,sl*z)
                    row.append((point,(32+3456*(start+span*a),1528+496*t),(0,0,t,0,0,0,0,0)))
                rows.append(row)
            return patch(title+str(side),rows,kind,rows[0][len(rays)//2][0])
        if species=='angelfish' and kind==5:
            # 两侧薄扇各自后掠，沿原片中线收窄为丝。根部同高，梢端略错开，侧看仍有两条弧线。
            times,sections = angel_pelvic()
            for t,line in zip(times,sections):
                row = []
                for j,(s,z) in enumerate(line):
                    a = j/(len(line)-1)
                    y = side*(.018+.16*t+.006*sin(pi*t)*sin(pi*a))
                    # 休止姿势已向两侧张开，给弧线留出上抬的长度。
                    p = (X(s+side*.024*t),sl*y,sl*(z+side*t*(.044+.013*t)-.05*t*t))
                    row.append((p,(32+3456*(start+span*a),1528+496*t),(0,0,t,0,0,0,0,0)))
                rows.append(row)
            return patch(title+str(side),rows,kind,rows[0][len(rays)//2][0])
        for t in FIN_ROWS:
            row = []
            for j,(s,z,u,v) in enumerate(rays):
                a = j/(len(rays)-1)
                h = sin(pi*t)
                y = .002*h*cos(6*pi*a)
                if kind==3:
                    # 鳍条埋入尾柄两侧，在鳞片消退处展开，再向鳍尖合拢。
                    width = .00055+.009*exp(-((s+t*(u-s)-.995)/.058)**2)
                    y = side*width*(.48+.52*sin(pi*a))+.0015*h*cos(4*pi*a)
                if kind==4:
                    # 鳍根贴着胸肌，鳍面向外张开，外缘略回扣。
                    y += side*(cut.get('sink',.80)*skull(X(s),sl*z)/sl+cut.get('spread',.42)*hypot(u-s,v-z)*(t-.16*t*t)+.014*h*sin(pi*a))
                if kind==5:
                    y += side*(min(cut.get('hip',.30)*wide(s),.6*skull(X(s),sl*z)/sl)+cut.get('splay',.28)*hypot(u-s,v-z)*t)
                weight = 1-(1-t)**3 if kind==4 else t
                if species=='angelfish' and kind in (1,2):
                    # 尾柄前的短棘不能跟主棘一起摆出全幅，否则短短一截鳍根会折回去。
                    reach = 1-exp(-((u-s)**2+(v-z)**2)/.36**2)
                    weight *= reach
                    y *= reach
                p = (X(s+t*(u-s)),sl*y,sl*(z+t*(v-z)))
                q = start+span*a
                row.append((p,(32+3456*q,1528+496*t),(0,0,weight,0,0,0,0,0)))
            rows.append(row)
        patch(title+str(side),rows,kind,rows[0][len(rays)//2][0],flip=kind==3 and side<0)

    tail,pec,pel = [native['fins'][k] for k in ('Caudal','Pectoral','Pelvic')]
    for k in native['fins']:
        if k not in ('Caudal','Pectoral','Pelvic'): fin(k,wild.KIND[k.rstrip('2')],native['fins'][k])
    for side in (-1,1):
        fin('Caudal',3,tail,side)
        fin('Pectoral',4,pec,side)
        fin('Pelvic',5,pel,side)
swim = dict(snout=.5,length=1,env=[.015,-.07,.16],pect_rest=.2)
meta = dict(swim=swim,sl=sl,eye=[rad*sl]*2,ppl=1950/sl,eyeRect=[256,256],eyeV2=True)
if ornament:
    swim.update(freq=freq,amp=amp,pect_rest=loft.REST[species])
    top,base = loft.STATIONS[species][0][2:]
    meta.update(tailAxis=sl*(top+base)/2,portrait=True,proportions=loft.proportions(species))
    if profile:=loft.portrait_profile(species): meta['shoulders'] = profile
    if sweep:=loft.dorsal_sweep(species): meta['dorsalSweep'] = sweep
    swim['lambda'] = wave
    meta.update(coats=ornamental.COATS[species],softFins=species in ('gold','guppy'))
if native:
    if species=='angelfish': meta['photoSails'] = True
    freq,amp,wave = cut['swim']
    swim.update(freq=freq,amp=amp,pect_rest=cut.get('rest',.2)); swim['lambda'] = wave
    top,base = stations[1][2:]                                       # 尾柄中线高度，尾鳍根部按它贴合
    meta.update(coats=cut['coats'],eyeRect=[256,512 if cut.get('tall') else 256],tailAxis=sl*(top+base)/2,**cut.get('meta',{}))
studio_mesh.export(parts,source,dst,species,meta,(X(eye),sl*height,sl*rad))
