"""观赏鱼的多视图放样。Blender 和烘焙器共用这里的比例，横向量纲为吻端到尾柄的标准体长。
原图坐标按宽 1344 标注，纵坐标向下。模型坐标 s 沿鱼身向后，z 向上。"""
import math
import numpy as np
from eyemap import fade
from portrait_points import PORTRAITS, VIEWS

# 侧面量到的吻端、中轴、尾柄、尾尖。金鱼同种内的长短尾有差异，按中间的长度分配投影。
# 每个主视样本同时决定额头的斜率、尾柄相对眼线的高度和尾扇的开口。
FRAMES = {
    'gold':   ('五花',64,524,823,1275),
    'ranchu': ('红白',85,543,1035,1263),
    'koi':    ('红白',76,425,1094,1267),
    'guppy':  ('蓝草',71,384,933,1274),
}

# 鳃缘、眼眶开口角标与胸鳍静息角。鳃弧在主体上由骨盖后缘向下颌回收。
GILL = {'gold':.357,'ranchu':.349,'koi':.263,'guppy':.254}
REST = {'gold':.065,'ranchu':.055,'koi':.042,'guppy':.073}
# 全长/体长、瞳心横坐标、眼半径、瞳心纵坐标、开孔上/下边、既有的泳姿参数。
FORM = {
    'gold':   (1.526,.136,.037,-.005,3,12,2.12,.42,1.12),
    'ranchu': (1.239,.121,.0355,.046,3,12,1.85,.39,1.07),
    'koi':    (1.173,.107,.0197,.036,3,11,1.55,.56,1.19),
    'guppy':  (1.385,.112,.036,.008,2,12,4.55,.55,.94),
}

# 俯视图中颅骨、肩、胸、腰与尾柄的半宽。眼前按正面瞳距校正，鳃后接回俯视量到的宽度。
WIDTHS = {
    'gold':[(0,.046),(.019,.066),(.038,.080),(.07,.096),(.108,.115),(.137,.132),(.19,.155),
            (.263,.181),(.357,.206),(.45,.225),(.54,.239),(.619,.245),(.697,.228),(.76,.195),
            (.814,.158),(.877,.102),(.92,.076),(.966,.058),(1,.017)],
    'ranchu':[(0,.041),(.021,.072),(.052,.1),(.089,.123),(.135,.139),(.196,.163),(.23,.18),
              (.292,.195),(.349,.206),(.446,.22),(.53,.234),(.61,.239),(.69,.224),(.775,.196),
              (.852,.148),(.913,.106),(.968,.073),(1,.017)],
    'koi':[(0,.025),(.022,.042),(.05,.059),(.078,.07),(.107,.080),(.145,.092),(.21,.108),
           (.263,.117),(.353,.125),(.45,.129),(.549,.126),(.645,.116),(.75,.092),(.838,.066),
           (.925,.046),(.97,.035),(1,.012)],
    'guppy':[(0,.020),(.027,.041),(.057,.055),(.094,.066),(.112,.07),(.154,.079),(.201,.09),
             (.254,.096),(.327,.101),(.398,.098),(.497,.091),(.575,.08),(.696,.065),(.797,.05),
             (.908,.033),(.972,.021),(1,.007)],
}

# 肉瘤、唇、尾柄处补齐原图没有标够的折点。兰寿上缘留出额冠分瓣的高度。
ENDS = {
    'gold':([(64,541,558),(76,515,582),(88,505,598),(103,496,611)],[(795,382,540),(814,395,519),(823,421,492)]),
    'ranchu':([(85,525,566),(98,486,586),(112,467,600),(130,428,620),(149,400,637)],
              [(985,363,548),(1014,401,533),(1035,426,509)]),
    'koi':([(76,419,440),(88,405,450),(101,393,460),(117,381,466)],[(1057,312,451),(1080,326,441),(1094,341,427)]),
    'guppy':([(71,373,381),(85,364,396),(99,347,410),(115,342,421)],[(892,306,451),(918,317,437),(933,331,418)]),
}


def guide(name):
    coat,x0,y0,x1,_ = FRAMES[name]
    lead,tail = ENDS[name]
    points = [p for p in PORTRAITS[name][coat]['outline'] if lead[-1][0]<p[0]<tail[0][0]]
    x,hi,lo = np.asarray(lead+points+tail).T
    axis = (x-x0)/(x1-x0)
    # 同体长的多尾鱼保留各自的斑纹。轮廓取主视和同种中位数，避免强行把长尾的眼和鳃盖后移。
    others = []
    for v in PORTRAITS[name].values():
        a,h,b = np.asarray(v['outline'],'d').T
        t = (a-a[0])/(a[-1]-a[0])
        others.append([(v['eye'][1]-np.interp(axis,t,line))/(a[-1]-a[0])+FORM[name][3] for line in (h,b)])
    target = np.median(others,axis=0)
    blend = .48*np.clip((axis-.12)*10,0,1)*np.clip((.98-axis)*12,0,1)
    z = (y0-np.stack([hi,lo]))/(x1-x0)
    z += blend*(target-z)
    if name=='gold':
        # 共同控制笼的低额在眼后接入肩部，过了鳃盖后缘就开始收缓。各尾再按原片放样。
        front = (axis>.03)&(axis<.60)
        z[0,front] = np.interp(axis[front],
            [.032,.052,.136,.234,.296,.374,.445,.572],
            [.031,.046,.081,.128,.187,.254,.308,.340])
    elif name=='ranchu':
        # 这里只量鳞背的拱度。额冠最后一瓣与背部之间的折口在控制笼上单独放样。
        rise = np.clip(np.minimum((axis-.236)/.084,(.566-axis)/.246),0,1)
        z[0] += .022*rise*rise*(3-2*rise)
    return axis,z[0],z[1]


def sections(name):
    """侧影与横向截面共用分站。把四个眼周保边环留在眼孔外，鳃盖处另加紧邻的三环。"""
    from orbit import spline
    eye,radius = FORM[name][1:3]
    # 俯视给断面，正面给两眼间距。只把眼位附近的半宽往正面读数收，保留真实鳃后转折。
    measured = []
    for view in PORTRAITS[name].values():
        (left,right,_,_,_,_,breadth),plan = VIEWS[view['image']]
        length = plan[-1][0]-plan[0][0]
        radii = [(hi-lo)*.5/length for _,lo,hi in plan]
        measured.append([radii[3]*(right-left)/breadth,radii[2],radii[3]])
    targets = np.median(measured,axis=0)
    width = spline(*np.array(WIDTHS[name]).T)
    axis,back,belly = guide(name)
    hi,lo = spline(axis,back),spline(axis,belly)
    g = GILL[name]
    a,b = eye-1.92*radius,eye+2.08*radius
    widest = max(WIDTHS[name],key=lambda row:row[1])[0]
    def half(s):
        value = width(s)
        for t,w,sigma in zip((eye,g,widest),targets,(.071,.089,.148)):
            value += np.clip(w-width(t),-.017,.017)*.44*math.exp(-((s-t)/sigma)**2)
        return float(value)
    stations = [.023,*([.037] if a>.052 else []),a,(a+eye)/2,eye,(b+eye)/2,b,
                *np.linspace(b,g-.017,4)[1:],g-.008,g,g+.009,g+.023,
                *np.linspace(g+.046,.86,11),.894,.926,.953,.973,.99]
    return [(float(s),half(s),float(hi(s)),float(lo(s))) for s in reversed(stations)]


STATIONS = {k:sections(k) for k in FORM}


def proportions(name):
    """同种各尾独立的尾柄位置、体高、体宽和胸鳍方向，顺序同花色格。全长不变。"""
    sl = 1/FORM[name][0]
    depth = max(high-low for _,_,high,low in STATIONS[name])*sl
    def breadth(view):
        top = VIEWS[view['image']][1]
        return (top[3][2]-top[3][1])/(top[-1][0]-top[0][0])
    def slope(view):
        rays = view['fins']['Pectoral']
        return math.atan2(sum(v-y for _,y,_,v in rays),sum(u-x for x,_,u,_ in rays))
    views = PORTRAITS[name]
    rest = slope(views[FRAMES[name][0]])
    width = np.median([breadth(v) for v in views.values()])*sl
    rows = []
    for view in views.values():
        outline = view['outline']
        nose = outline[0][0]
        length = max(x for _,_,x,_ in view['fins']['Caudal'])-nose
        stem = (outline[-1][0]-nose)/length
        height = max(low-high for _,high,low in outline)/length
        rows.append([round(float(x),6) for x in (stem-sl,height/depth,stem*breadth(view)/width,slope(view)-rest)])
    return rows


def dorsal_sweep(name):
    """孔雀鱼的红礼服背鳍向尾扇延伸。只放长最后一根鳍基以后的部分，让鳍根保持原位。"""
    if name!='guppy': return None
    views = PORTRAITS[name]
    def station(view,column):
        nose,stem = (view['outline'][i][0] for i in (0,-1))
        return (max(ray[column] for ray in view['fins']['Dorsal'])-nose)/(stem-nose)
    base = views[FRAMES[name][0]]
    start,end = station(base,0),station(base,2)
    return [[round(start,6),round(end,6),round(station(view,2)-end,6),0] for view in views.values()]


def shoulder_basis(s):
    """四个互相叠合的光滑截面，从额骨到鳃盖后缘。以标准体长为单位，过背鳍根位移归零。"""
    t = (np.asarray(s)[...,None]-np.array([.09,.18,.27,.36]))/.14
    return np.maximum(0,1-t*t)**3


def portrait_heights(name,s):
    """把各尾原图的眼线上方高度还原到共同的静息体形。"""
    ratio = FORM[name][0]
    heights = []
    for view,(delta,height,_,_) in zip(PORTRAITS[name].values(),proportions(name)):
        x,top,_ = np.asarray(view['outline']).T
        length = x[-1]-x[0]
        # 轮廓标点沿鳞片内缘走，向外补回约三像素的半透明边。肉瘤直接量到外沿。
        at = x[0]+s*length
        line = np.interp(at,x,top)-3
        if 'wen' in view:
            wx,wy = np.asarray(view['wen']).T
            line = np.interp(at, np.r_[wx,x[x>wx[-1]]], np.r_[wy,top[x>wx[-1]]-3])
        guide = (view['eye'][1]-line)/length
        heights.append(guide*(1+delta*ratio)/height)
    return np.array(heights).T


def shoulders(name):
    """逐尾按本身的眼线和尾柄量肩高。先扣除个体长高比例，再拟合控制笼以外的体积。"""
    if name not in ('gold','ranchu'): return None
    _,_,radius,eye = FORM[name][:4]
    axis,_,back,_ = np.array(STATIONS[name][::-1]).T
    s = np.linspace(.08,.41,67) if name=='gold' else np.linspace(.19,.43,49)
    base = np.interp(s,axis,back)-eye
    lift = portrait_heights(name,s)-base[:,None]
    # 兰寿额冠还有独立分瓣，保留控制笼给出的整体拱度，只拟合两尾在鳃后那段的高度差。
    first = 2 if name=='ranchu' else 0
    if first: lift -= lift.mean(axis=1,keepdims=True)
    weights = np.zeros((4,lift.shape[1]))
    weights[first:] = np.linalg.lstsq(shoulder_basis(s)[:,first:],lift,rcond=None)[0]
    return dict(rim=round(eye+radius+.006,6),weights=weights.T.round(6).tolist())


def portrait_profile(name):
    """兰寿的额冠与肩部分开量，导出时合在原有四个截面里，游动时一起修正法线。"""
    profile = shoulders(name)
    if name!='ranchu': return profile
    # 单独拟合鼻梁至末瓣前的两站。去掉共同的分瓣弧度和肩部已经给出的位移，避免叠加两遍。
    s = np.linspace(.036,.216,37)
    height = portrait_heights(name,s)
    basis = shoulder_basis(s)
    weights = np.array(profile['weights']).T
    residual = height-height.mean(axis=1,keepdims=True)-basis@weights
    # 截面彼此重叠，前两站的尾端也会带动折口后的鳞背。让补偿量在首排鳞和肩部末站归零。
    hold = shoulder_basis([WEN_STATIONS[0]+.014,.36])
    crown = np.vstack((np.eye(2),np.linalg.solve(hold[:,2:],-hold[:,:2])))
    weights += crown@np.linalg.lstsq(basis@crown,residual,rcond=None)[0]
    profile['weights'] = weights.T.round(6).tolist()
    return profile


def shoulder_lift(s,h,profile,index):
    """同 portrait.js 的三维静息形体。只在眼眶以上放样，保留下颌、眼孔及胸鳍根位置。"""
    # 眼前的鼻梁低于眶缘，随颅骨逐步降低遮罩下界，避免眼睛前面出现小台阶。
    lower = profile['rim']-2.9*np.maximum(.11-s,0)**2
    a = np.clip((h-lower)/np.maximum(.021,.52*s-.04),0,1)
    return (shoulder_basis(s)@profile['weights'][index])*a*a*(3-2*a)


def width_at(name,s,b,w):
    """在相同的背腹线之间放样。高背金鱼胸腹比肩宽，兰寿在眼眶的上、下方各有一对肉瘤。"""
    a = math.sqrt(max(0,1-b*b))
    def hill(x,y,l,h):
        return math.exp(-((s-x)/l)**2-((b-y)/h)**2)
    if name=='gold':
        trunk = min(1,max(0,(s-.23)*6),max(0,(.93-s)*7))
        w *= 1-trunk*(.22*b+.115*b*b)
        w += .016*hill(.226,-.24,.084,.40)+.013*hill(.159,.37,.061,.35)
        # 正面眼眶上沿接额骨，眼下收向吻角。眼平面由眼睑整圈拟合，不能只移动眼球。
        w += .018*hill(.130,.55,.069,.32)-.004*hill(.13,.035,.068,.32)
    elif name=='ranchu':
        w += .088*hill(.131,-.49,.122,.355)+.080*hill(.151,.60,.113,.347)
        w += .022*hill(.063,.03,.045,.52)+.018*hill(.24,-.17,.07,.38)
        w -= .035*hill(.083,.06,.088,.81)
        w += .006*hill(.133,.24,.060,.30)
    elif name=='guppy':
        w += .008*hill(.126,.19,.037,.49)+.013*hill(.125,.09,.085,.70)
        w *= 1-.083*b*min(1,s*4)
    else:
        w += .011*hill(.118,.19,.039,.37)+.005*hill(.203,-.06,.054,.56)
        w *= 1+.036*b
    return a*w


def arc_v(b):
    """保留背腹圆弧的同时多分一些纹素到侧面，减少高体鱼鳞缘被纵向抹糊。"""
    b = min(1,max(-1,b))
    return .36*math.acos(b)/math.pi+.32*(1-b)


def latitude(v):
    a = np.linspace(0,np.pi,1025)
    return np.sign(v)*np.interp(abs(v),.36*a/np.pi+.32*(1-np.cos(a)),a).astype('f')


WEN_STATIONS = (.242,.244,.251,.258,.271,.295,.309,.332)


def wen_edge(angle):
    """兰寿肉瘤后缘，按侧面、俯视图从顶心量到颊垫。纵站从控制笼吻端算，贴图与网格共用。"""
    return np.interp(np.abs(angle)*16/np.pi,np.arange(len(WEN_STATIONS)),WEN_STATIONS)


def wen_span(angle):
    """保留最后一瓣的全部宽度，仅在短环收至原有鳃盖的那一格退回面颊。"""
    return fade(len(WEN_STATIONS)-1-np.abs(angle)*16/np.pi)


def _wen_rim(verts,faces,outline,eye_row,sl,hi,lo,wide):
    """在眼眶与鳃盖保边环之间绕额冠插入短环，绕过两颊后收在原来的面内。"""
    n = len(outline)
    rear = eye_row-2
    def at(row,j): return row*n+j%n
    # 从背向头依次为鳞背、第一排鳞根、沟底、肉瘤反折的边和最后一瓣。仅改变上半部皮肤。
    ribs = [(.042,0),(.014,.002),(.005,.001),(0,-.004),
            (-.005,.005),(-.013,.011),(-.021,.013),(-.032,.014)]
    end = len(WEN_STATIONS)-1
    strips = []
    for k,(offset,amount) in enumerate(ribs):
        strip = []
        for j in range(-end,end+1):
            if abs(j)==end:
                # 末端共用原来的两个顶点，封住短环，眼眶和下颌的拓扑保持不动。
                strip.append(at(rear+int(offset<0),j))
                continue
            a,b = outline[j]
            edge = WEN_STATIONS[abs(j)]
            # 靠近颊垫时可用的鳞背变窄，不能让新环越过后方的鳃盖环。
            s = edge+offset*(min(1,(.326-edge)/.052) if offset>0 else 1)
            height = amount*min(1,max(0,(b-.22)*4))
            # 冠顶中间是宽圆的末瓣，左右小瓣稍高。沟的两边仍各自有一圈保边。
            height += .0108*b**5*math.exp(-((s-.251)/.052)**2)
            height -= .0021*b**24*math.exp(-((s-.227)/.010)**2)
            y = math.copysign(width_at('ranchu',s,b,wide(s)),a)+a*height
            z = .5*((1+b)*hi(s)+(1-b)*lo(s))+b*height
            uv = (48+3900*s,752+math.copysign(720*arc_v(b),a))
            vertex = ((.5-sl*s,sl*y,sl*z),uv,(0,0,0,1,0,0,0,0))
            if k==0 or k==len(ribs)-1:
                index = at(rear+int(k!=0),j)
                verts[index] = vertex
            else:
                index = len(verts)
                verts.append(vertex)
            strip.append(index)
        strips.append(strip)
    for u,v in zip(strips,strips[1:]):
        for j in range(2*end):
            faces.append(list(dict.fromkeys([u[j],u[j+1],v[j+1],v[j]])))
    return rear,end


def body(name):
    """从尾骨到口腔底的一张闭合皮肤。眼眶在颅骨曲面上开孔，孔口环直接交给 orbit.Socket 收边。"""
    from orbit import spline
    from math import sin,cos,pi,exp
    ratio,eye,radius,_,upper,lower = FORM[name][:6]
    sl = 1/ratio
    stations = STATIONS[name]
    axis,half,back,belly = np.array(stations).T
    hi,lo,wide = (spline(axis,v) for v in (back,belly,half))
    def section(x,z):
        s = (.5-x)/sl
        high,low = hi(s),lo(s)
        b = min(1,max(-1,(2*z/sl-high-low)/(high-low)))
        return s,b
    def skull(x,z):
        s,b = section(x,z)
        r = width_at(name,s,b,wide(s))
        if name=='ranchu':
            # 俯视能看到两侧虹膜的上半圈。把眶上缘收向额骨，眼下缘落在颊垫上。
            # 眼睑、虹膜和角膜一起贴合这个斜面，三者之间的间距由 Socket 保持。
            along,up = s-eye,z/sl-FORM[name][3]
            # 吻侧眶缘接近竖直，背侧的前后高差也较小。保留这一点扭曲，正面才不会斜成一条缝。
            orbit = .1305+.41*along-.216*up-.26*along*up/radius
            r += (orbit-r)*fade((.077-math.hypot(along,up))/.036)
        return sl*r
    def uv_at(x,z,side):
        s,b = section(x,z)
        return 48+3900*s,752+side*720*arc_v(b)

    # 下颌和上颌半径分别控制，两层唇沿向里收到腭，内折环仍留有张口的空间。
    # 每行依次是纵站、宽度系数、背、腹、口角后退量。
    lip = {'gold':.052,'ranchu':.048,'koi':.038,'guppy':.022}[name]
    tall = {'gold':1.13,'ranchu':1.21,'koi':.88,'guppy':.62}[name]
    mouth = [(.014,1.17,.037,-.035,.008),(.005,1.06,.025,-.021,.012),
             (.000,1,.015,-.009,.016),(.001,.93,.005,-.001,.015),
             (.011,.89,.013,-.006,.010),(.029,.79,.016,-.008,.006),
             (.049,.64,.016,-.007,.002),(.061,.46,.014,-.005,0)]
    ring_u = [.014,.006,0,-.0026,-.0045,-.0065,-.0083,-.0097]
    if name=='koi':
        # 锦鲤侧面上唇越过下唇，口角在眼前半程。侧边横跨鼻下到颊面，唇环向下转折后再内收。
        mouth = [(.014,1.03,.025,-.038,.041),(.003,1.11,.011,-.036,.045),
                 (.002,1.075,.006,-.032,.045),(-.005,1.09,-.004,-.023,.048),
                 (.003,.95,-.008,-.011,.043),
                 (.012,.82,-.003,-.015,.040),(.029,.73,.009,-.013,.030),
                 (.049,.57,.013,-.009,.019),(.063,.41,.014,-.005,.008)]
        ring_u.insert(2,.003)
    mouth_z = {'gold':-.034,'koi':-.004,'ranchu':.003,'guppy':.006}[name]
    n = 32
    outline = [(sin(j*pi/(n//2)),cos(j*pi/(n//2))) for j in range(n//2+1)]
    outline[-1] = (0,-1)
    outline += [(-a,b) for a,b in outline[-2:0:-1]]
    st = [(1.002,.00035,back[0]-.016,belly[0]+.016,0)]+[(*row,0) for row in stations]
    m = len(st)
    st += [(s,lip*w,mouth_z+tall*h,mouth_z+tall*l,sweep) for s,w,h,l,sweep in mouth]
    start = min(range(m),key=lambda i:abs(st[i][0]-eye-2.08*radius))
    stop = start+4
    verts,faces = [],[]
    for i,(s,w,top,bottom,sweep) in enumerate(st):
        for j,(a,b) in enumerate(outline):
            side = 1 if j<=n//2 else -1
            actual = s+sweep*a*a
            z = (top+bottom+(top-bottom)*b)*.5
            y = a*w
            slit = lift = 0
            if i<m:
                if i<4:
                    # 尾骨末端沿背腹肩部回收，略伸入尾叶。
                    actual -= (.023,.014,.006,.002)[i]*b*b
                flap = max(0,1-((b+.048)/.75)**2)**1.45
                g = GILL[name]
                # 鳃盖向腹线的方向内收，折痕在背、腹两端平顺消失。环距随弧度变化，保留连续纹理。
                arc = {'gold':.071,'koi':.045,'ranchu':.077,'guppy':.036}[name]
                distance = s-g
                pull = (b-.15)**2*abs(a)*arc*exp(-(distance/.101)**2)
                actual -= pull
                half_width = w
                if pull>.00001:
                    z = (hi(actual)*(1+b)+lo(actual)*(1-b))*.5
                    half_width = wide(actual)
                band = max(0,1-abs(distance+.008)/(.023 if name=='guppy' else .034))
                lift = flap*band**1.5*(1 if distance<0 else .1)
                slit = flap*max(0,1-abs(distance)/.012)
                volume = (.0045*band-.008*max(0,1-abs(distance)/.008))*flap
                y = side*(width_at(name,actual,b,half_width)+volume)
                if name=='ranchu':
                    # 鼻梁正中与两边肉瘤之间留沟，额冠在眼眶后上方鼓起，末瓣单独收边。
                    z += .015*exp(-((s-.14)/.088)**2)*b**4*max(0,b)*(1-1.6*exp(-(a/.23)**2))
                    if i==start: z += .013*max(0,(b-.85)/.15)
                    actual -= .009*exp(-((s-.074)/.056)**2-((abs(a)-.8)/.3)**2)
                s_uv = actual
                if name=='koi' and s<.069:
                    # 最前两圈侧面向颊后收，给翻出的口角留出空间。眼眶以后的横截面不动。
                    ahead = (.069-s)*a*a
                    below = max(0,-b)
                    actual += .82*ahead+.018*below**2
                    z -= .42*ahead+.012*below
                if name=='koi' and s<.09:
                    # 侧面眼前的弧线在鼻瓣下方先鼓起，唇峰上方才向内缩，避免尖锥形的吻。
                    actual -= np.interp(s,[.023,.037,.069,.088],[.014,.015,.008,0])*max(0,b)**2
            else:
                # 口角低于唇峰，铰点朝鳃侧收，避免正面只有一道水平裂缝。
                z -= (.0095 if name in ('gold','ranchu') else .0055)*a*a
                if name=='koi':
                    # 吻角向下、向后收拢。让腹侧内折环和外唇一起收，张嘴时能看见完整的厚度。
                    level = (0,1,1.5,2,3,4,5,6,7)[i-m]
                    z -= .015*a*a*max(0,1-.13*level)
                    actual += .0125*max(0,-b)*max(0,1-.15*level)
                    if i<m+2:
                        actual -= (.010 if i==m else .005)*max(0,b)**2
                s_uv = ring_u[i-m]
            x = .5-actual*sl
            jaw = max(0,min(1,(x-.455)/.028))*max(0,min(1,.065-1.84*b))
            v = 752+side*720*arc_v(b)
            verts.append(((x,sl*y,sl*z),(48+3900*s_uv,v),(jaw,lift,0,-1 if i>=m and s_uv<0 else 1,slit,0,0,0)))
    fold,end = _wen_rim(verts,faces,outline,start,sl,hi,lo,wide) if name=='ranchu' else (-1,0)
    for row in range(len(st)-1):
        for j in range(n):
            if row==fold and (j<end or j>=n-end): continue
            if start<=row<stop and (upper<=j<lower or n-lower<=j<n-upper): continue
            a,b = row*n+j,row*n+(j+1)%n
            faces.append([a,b,b+n,a+n])
    for j in range(n//2):
        faces.append(list(dict.fromkeys((j,j+1,(-j-1)%n,(-j)%n))))
    faces.append(list(range((len(st)-1)*n,len(st)*n)))
    loop = [(i,upper) for i in range(start,stop)]+[(stop,j) for j in range(upper,lower)]
    loop += [(i,lower) for i in range(stop,start,-1)]+[(start,j) for j in range(lower,upper,-1)]
    borders = {sign:[i*n+(sign*j)%n for i,j in loop] for sign in (-1,1)}
    return outline,verts,faces,borders,skull,uv_at
