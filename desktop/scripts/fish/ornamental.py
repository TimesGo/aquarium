"""桌面观赏鱼的造型参数。每尾按图集顺序取花色。"""
from loft import FORM

COATS = {
    'koi':['红白','大正三色','昭和','丹顶','芥子'],
    'gold':['橙白','朱红','五花','红白','银红','墨'],
    'ranchu':['红白','橙红'],
    'guppy':['蓝草','红礼服'],
}

# 展开图下沿的鳍区，单位为 1728 像素可用宽度的比例。网格和贴图共用起点、跨度、主鳍条数。
# 一片单尾的两个面必须读同一条鳍纹。双尾的两叶、锦鲤的两把胸鳍可独立着色。
# 锦鲤和琉金主条数参考 species/{koi,gold}.json 的 facts.rays，其余为造型近似。
FIN_BANDS = {
    'koi': {
        'Caudal':(0,.31,19), 'Dorsal':(.325,.225,21), 'Anal':(.565,.06,6),
        'Pectoral':(.64,.12,16), 'Pectoral2':(.775,.12,16), 'Pelvic':(.91,.09,9),
    },
    'gold': {
        'Caudal':(0,.262,21), 'Caudal2':(.276,.262,21), 'Dorsal':(.553,.18,19),
        'Anal':(.746,.052,6), 'Pectoral':(.812,.11,14), 'Pelvic':(.937,.063,8),
    },
    'ranchu': {
        'Caudal':(0,.31,21), 'Caudal2':(.326,.31,21), 'Anal':(.653,.085,6),
        'Pectoral':(.755,.14,14), 'Pelvic':(.912,.088,8),
    },
    'guppy': {
        'Caudal':(0,.60,19), 'Dorsal':(.617,.19,8), 'Gonopodium':(.82,.03,3),
        'Pectoral':(.865,.07,12), 'Pelvic':(.95,.05,6),
    },
}


def fin_band(name,title,side):
    bands = FIN_BANDS[name]
    return bands[title+'2' if side<0 and title+'2' in bands else title][:2]


def barbels(patch,sl):
    """两对口须从吻侧埋入，前短后长，渐细向后弯。"""
    from math import cos, sin, pi
    for side in (-1,1):
        for i,(start,width,length) in enumerate([(.029,.024,.025),(.048,.036,.051)]):
            rings = []
            for t in (0,.13,.31,.54,.78,.94,1):
                row = []
                r = (.0017+.0037*i)*(1-.91*t**1.36)
                for j in range(8):
                    a = j*pi/4
                    # 正面图里短须沿上嘴角向两边伸，长须从唇瓣后侧垂落，末端微卷。
                    x = start+length*(-.092*t+.25*t*t)+r*cos(a)
                    y = width+length*((1.21 if i==0 else .34)*t+.12*sin(pi*t))+r*sin(a)
                    z = -.006-.013*t if i==0 else -.021-length*(1.18*t-.23*t*t)
                    jaw = .12 if i==0 else .08
                    row.append(((.5-sl*x,side*sl*y,sl*z),(104+58*t,752+side*(474+j)),(jaw,0,0,0,0,0,0,0)))
                rings.append(row)
            patch(f'Barbel {side} {i}',rings,0,(0,0,0),True,side<0,1)


def wen_offset(s,y,z):
    """额冠、鼻侧圆瓣和下颊在三个方向各自鼓起。单位为标准体长，左右共用同一组断面。"""
    from math import copysign, exp
    r = abs(y)
    def pad(u,v,h,depth,width,height):
        return exp(-((s-u)/depth)**2-((r-v)/width)**2-((z-h)/height)**2)
    # 唇线两侧各有一个向前凸的圆瓣，在唇角和颊垫之间收出浅沟。
    lip = exp(-(y/.072)**2-((z+.030)/.058)**2-((s+.004)/.050)**2)
    nose = pad(.025,.076,.019,.056,.026,.031)
    wing = pad(.035,.087,.020,.063,.035,.037)
    crease = pad(.031,.091,-.024,.052,.035,.015)
    corner = pad(.023,.046,-.009,.032,.014,.040)
    cheek = pad(.054,.129,-.041,.084,.068,.053)
    lower = pad(.104,.143,-.060,.087,.062,.053)
    chin = pad(.012,0,.008,.074,.075,.059)
    muzzle = pad(.013,0,.037,.037,.042,.029)
    # 冠顶分左右两瓣，中间的鼻梁向下收到鼻头。眼后的颞部另向外包住鳃盖前缘。
    bridge = pad(.036,0,.078,.075,.077,.074)*min(1,max(0,z*16))
    brow = pad(.101,.052,.170,.067,.045,.060)
    cleft = pad(.119,0,.178,.063,.017,.048)
    temple = pad(.165,.155,.123,.074,.063,.053)
    fold = pad(.125,.110,.161,.077,.021,.045)
    upper = pad(.176,.064,.203,.051,.052,.051)
    forward = .015*lip+.011*muzzle+.033*nose-.010*crease-.005*corner+.004*cheek+.008*lower
    forward += .022*bridge+.012*brow-.008*cleft+.022*temple-.009*fold+.002*upper
    wide = (.027*wing+.005*cheek+.019*lower+.027*temple-.008*fold+.020*brow)*min(1,r*15)
    high = -.017*chin-.004*nose-.018*cheek-.020*lower+.010*temple-.006*fold+.003*brow+.008*upper
    return forward,copysign(wide,y),high


def wen_domes(fore,z,out):
    """沿实际体表放样。额冠的纵向顺着额头上拱，圆鼻瓣和下颊绕向两侧。"""
    import numpy as np
    from eyemap import fade
    r = abs(out)
    arc = .8*fore+.6*z
    wrap = .8*fore+.6*r
    # 用相邻大瓣的高度差找褶底。远离第二瓣时，表面保持圆弧，不给每瓣勾一圈线。
    first = np.full_like(z,-4)
    second = first.copy()
    def pad(u,v,width,height,penalty=0):
        nonlocal first,second
        shape = 1-(u/width)**2-(v/height)**2-penalty
        second = np.maximum(second,np.minimum(first,shape))
        first = np.maximum(first,shape)
    pad(arc-.074,r,.054,.075)
    pad(arc-.149,r-.047,.063,.062)
    pad(arc-.235,r-.049,.063,.062)
    pad(arc-.307,r-.042,.053,.067)
    flank = (np.maximum(.132-r,0)/.038)**2
    pad(fore-.092,z-.121,.055,.054,flank)
    pad(fore-.164,z-.134,.061,.064,flank)
    pad(fore-.238,z-.101,.072,.078,flank)
    pad(.34*fore+.94*r-.079,z-.014,.049,.044)
    pad(wrap-.174,z+.056,.111,.081)
    support = fade((r-.045)/.033)+fade((z-.035)/.042)
    support = np.minimum(1,support)*fade((.30-fore)/.086)*fade((z+.143)/.067)
    cleft = np.exp(-((first-second)/.23)**2)*fade((second+.6)/.65)
    cleft += .66*np.exp(-(r/.009)**2-((arc-.205)/.082)**2)
    cap = np.sqrt(np.clip((first+.1)/1.1,0,1))
    return support*(cap-.18*cleft),support*(.17*cleft+.10*(1-cap))


def wen_limits(mesh):
    """额冠根部随纬度向后弯。细分前后都从同一条贴图分界量到每个顶点。"""
    import numpy as np
    from loft import latitude, wen_edge
    turn = np.zeros(len(mesh.vertices))
    uv = mesh.uv_layers.active.data
    for loop in mesh.loops:
        turn[loop.vertex_index] = ((1-uv[loop.index].uv.y)*2048-752.5)/720
    return wen_edge(latitude(turn))


# 兰寿一侧鼻瓣的中心和三轴半径，依次沿体长、半宽和高度。上色也沿同一椭球展开。
NOSE_CENTER = (.040,.094,.005)
NOSE_RADII = (.049,.054,.047)


def wen_face(s,r,z,orbit,edge):
    """给眼睛上方留出视线，鼻瓣从唇角向两侧鼓出。输入和位移都以标准体长为单位。"""
    import numpy as np
    from eyemap import fade
    # 额侧大瓣的外缘绕向眼后，中央两列冠瓣留在原位。保留眶口及冠背收口的保边环。
    arch = fade((z-.071)/.041)*fade((orbit-.038)/.026)
    back = .056*arch*fade((r-.049)/.106)*fade((edge-s-.046)/.130)
    inset = .025*arch*fade((r-.051)/.076)*fade((.172-s)/.071)
    inset += .016*arch*fade((r-.181)/.041)*fade((.270-s)/.066)
    # 正面量出鼻瓣中心与直径，斜面量前凸。只移动外层皮肤，活动唇和眼睑仍用原来的权重。
    x,y,h = s-NOSE_CENTER[0],r-NOSE_CENTER[1],z-NOSE_CENTER[2]
    dist = np.sqrt((x/NOSE_RADII[0])**2+(y/NOSE_RADII[1])**2+(h/NOSE_RADII[2])**2)
    pad = fade((1.46-dist)/.44)*fade((r-.048)/.024)*fade((.084-s)/.028)
    grow = .88*pad*(1/np.maximum(dist,.32)-1)
    # 只收回靠眼的上角，下半瓣仍从唇边包到面颊。
    corner = pad*fade((r-.111)/.020)*fade((z-.008)/.026)
    return back+x*grow,y*grow-inset-.010*corner,h*grow


def wen_sculpt(body,sl):
    """在两级细分之间雕大瓣。把第一级连同口鳃形态键写回网格，第二级重新计算平滑法线。"""
    import bpy
    import numpy as np
    from eyemap import fade
    sub = body.modifiers['Catmull-Clark']
    sub.levels = 1
    sub.use_limit_surface = False
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = bpy.data.meshes.new_from_object(body.evaluated_get(graph),preserve_all_data_layers=True,depsgraph=graph)
    keys = {}
    for key in list(body.data.shape_keys.key_blocks)[1:]:
        key.value = 1
        graph.update()
        keys[key.name] = np.array([v.co[:] for v in body.evaluated_get(graph).data.vertices])
        key.value = 0
    sub.use_limit_surface = True
    sub.render_levels -= 1
    body.data = mesh
    points = np.array([v.co[:] for v in mesh.vertices])
    x,y,z = points.T
    s,z,r = (.5-x)/sl,z/sl,abs(y)/sl
    _,eye,radius,height = FORM['ranchu'][:4]
    orbit = np.hypot(s-eye,z-height)
    edge = wen_limits(mesh)
    free = fade((orbit-1.30*radius)/.038)*fade((edge-s-.018)/.041)
    # 正中的鼻梁和下颌保留控制笼给定的弧度，分瓣沿额侧和颊垫绕到鳃前。
    free *= fade(s/.045)*(.20+.80*fade((r-.037)/.082))
    free *= .52+.48*fade((z+.046)/.11)
    cap,shadow = wen_domes(s,z,r)
    normal = np.array([v.normal[:] for v in mesh.vertices])
    shift = (sl*free*(.013*cap-.044*shadow))[:,None]*normal
    ds,dr,dz = wen_face(s,r,z,orbit,edge)
    shift += sl*np.stack([-ds,np.sign(y)*dr,dz],axis=1)
    mesh.vertices.foreach_set('co',(points+shift).astype('f').ravel())
    body.shape_key_add(name='Basis')
    for name,co in keys.items():
        key = body.shape_key_add(name=name,from_mix=False)
        key.value = 0
        key.data.foreach_set('co',(co+shift).astype('f').ravel())


def wen(body,sl):
    import bpy
    from mathutils import Vector
    _,eye,radius,height = FORM['ranchu'][:4]
    # 额冠的末瓣已在控制笼上反折。随机分瓣只能落在前方，不能跨过收口再把沟底顶起来。
    edge = wen_limits(body.data)
    mask = body.vertex_groups.new(name='额冠与颊垫')
    for v in body.data.vertices:
        x,y,z = v.co
        s = (.5-x)/sl
        if not -.025<s<.29: continue
        orbit = ((s-eye)**2+(z/sl-height)**2)**.5
        fade = min(1,max(0,(orbit-1.4*radius)*23))
        # 三个形态键共用位移，眼眶和冠背折口都不参与鼓起。
        rim = min(1,max(0,(edge[v.index]-s-.014)/.048)) if z>0 else 1
        shift = Vector(wen_offset(s,y/sl,z/sl))*float(sl*fade*rim)
        for key in body.data.shape_keys.key_blocks:
            key.data[v.index].co += shift
        v.co += shift
        weight = fade*min(1,(.29-s)*16)*min(1,(s+.025)*13)
        if z>0: weight *= min(1,max(0,(edge[v.index]-s-.021)/.040))
        weight *= min(1,max(0,(z/sl+.19)*10))*min(1,max(0,(abs(y/sl)+max(0,z/sl)-.052)*11))
        # 鼻侧圆瓣和两颊保留完整的弧面，细小沟回交给贴图。
        if z<sl*.07: weight *= .25+.75*min(1,max(0,(z/sl-.02)/.05))
        if weight: mask.add([v.index],weight,'REPLACE')
    wen_sculpt(body,sl)
    field = bpy.data.textures.new('头瘤分瓣',type='VORONOI')
    field.noise_scale = .058
    field.distance_metric = 'DISTANCE_SQUARED'
    mod = body.modifiers.new(name='额冠与颊垫',type='DISPLACE')
    mod.texture,mod.vertex_group,mod.strength,mod.mid_level = field,mask.name,-.019,.59
