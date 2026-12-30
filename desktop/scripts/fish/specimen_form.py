"""把同尾侧、俯、正面配到原生鱼的三维控制笼。全部计算只在制作时发生。"""
import numpy as np
from specimen_points import ANGEL_PELVIC, FIN_ROWS, LIMITS, PLATES, keys


def fit(name, grid, old, eye, gill, shape):
    """侧影遮挡处保留实拍截面。俯视量半宽，用正面的瞳距校正眼后到鳃盖，鼻唇保留可活动的厚度。"""
    view = PLATES[name]
    x,back,belly = np.array(view['outline'],float).T
    length = x[-1]-x[0]
    station = (x-x[0])/length
    lip = (back[0]+belly[0])/2
    silhouette = np.array([(lip-back)/length,(lip-belly)/length])
    tx,_,half = np.array(view['top'],float).T
    side = np.array([np.interp(grid,station,y) for y in silhouette])
    width = np.interp(grid,(tx-tx[0])/(tx[-1]-tx[0]),half/(tx[-1]-tx[0]))
    ex,ey,outer,_ = view['eye']
    es = .84*(ex-x[0])/length+.16*eye[0]
    ez = .84*(lip-ey)/length+.16*eye[1]
    er = .80*outer/length+.20*eye[2]
    w,h,l = np.array([old(s) for s in grid]).T
    blend = np.interp(grid,[0,.05,.14,.82,.985],[.23,.67,.84,.82,.25])
    w += (np.clip(width,.70*w,1.5*w)-w)*blend
    # 截面平滑会把最宽处压回去。用同尾俯视补肩宽，唇与尾骨保持实测厚度。
    # 共用网格的雌雄鳑鲏按两份俯视、正面取均值。
    samples = [np.array(PLATES[key]['top'],float).T for key in keys(name)]
    peak = np.mean([r.max()/np.ptp(u) for u,_,r in samples])
    shoulder = np.interp(grid,[0,.035,.16,.60,.9,.985],[0,.12,1,1,.23,0])
    # 黄金吊的高扁截面在导出后最大宽度比控制笼小约 5%，眼眶处的收缩较小。
    if name=='ytang': peak *= 1.046
    w += w*np.clip(peak/w.max()-1,-.12,.16 if name=='ytang' else .12)*shoulder
    mix = np.interp(grid,[0,.03,.09,.85,.99],[.35,.68,.87,.87,.60])
    h,l = np.array([h,l])*(1-mix)+side*mix
    if name=='ytang':
        # 背、臀鳍下方的鱼皮仍然能看到。按导出断面补回中后段，吻端和尾骨不动。
        h += np.interp(grid,[0,.12,.30,.51,.73,.88,.985],[0,-.005,0,.008,.014,.009,0])
        l -= np.interp(grid,[0,.19,.50,.75,.93,.985],[0,.007,.012,.019,.011,0])
    # 眼心的横向位置由整圈眼睑拟合，不能用眼心那一站的最大体宽代替。
    # 按 Socket 的 48 个边界点估计眼平面，再让眶周截面共同托起两侧眼球，鳃盖后归零。
    theta = np.arange(48)*np.pi/24
    q = es+er*np.cos(theta)
    high,low = np.interp(q,grid,h),np.interp(q,grid,l)
    b = np.clip((2*(ez+er*np.sin(theta))-high-low)/(high-low),-1,1)
    surface = np.sqrt(1-b*b)*np.array([shape(name,s,v) for s,v in zip(q,b)])
    # 二十边截面细分后，正面体宽按三次样条的极限点收缩。先扣除这部分再拟合半瞳距。
    extent = w.max()*(2+np.cos(np.pi/10))/3
    target = np.mean([2*PLATES[key]['front'][2]/LIMITS[key][0] for key in keys(name)])*extent
    if name=='ytang': target -= .024*extent
    pad = np.exp(-((grid-es)/(.078+.23*es))**2)*np.minimum(1,grid/.055)
    plane = (np.interp(q,grid,w)*surface).mean()
    reach = (np.interp(q,grid,pad)*surface).mean()
    w += pad*np.clip((target-plane-.135*er)/reach,-.012,.018)
    at = lambda s: [float(np.interp(s,grid,v)) for v in (w,h,l)]
    g = .75*(view['gill']-x[0])/length+.25*gill
    return at,(es,ez,er),g


def fin_rays(key, part):
    """从原图量鳍条。将外缘投到鳍基，在同一扇心发出不相交的射线，保留叉尾的凹口。
    坐标先在原图上算；图集和网格使用相同的根、梢，变形时不会串到相邻鳍条。"""
    view = PLATES[key]
    x,back,belly = np.array(view['outline'],float).T
    length = x[-1]-x[0]
    edge = view['fins'][part]
    if part=='Caudal':
        # 尾根附近的点用来标两叶张角，不是短鳍条。把它们与鳍梢等权会在相邻两条间
        # 形成一根极长的窄三角，摆动时末梢会翻折。首末条都沿外缘伸到叶片后半段。
        # 神仙鱼的方尾从两个长角之间展开。前侧斜边不参与布根，否则角上的前两根会
        # 以不同的展向进度到达同一处，两层薄膜在转弯时相交。
        start = .80 if key=='angelfish' else .54
        outer = np.flatnonzero(np.asarray(edge)[:,0]>x[-1]+start*(max(i for i,j in edge)-x[-1]))
        edge = edge[outer[0]:outer[-1]+1]
        a = x[-1]-.047*length
        hi,lo = (np.interp(a,x,v) for v in (back,belly))
        root = np.array([[a,hi+.11*(lo-hi)],[a,lo-.11*(lo-hi)]])
    else:
        root,edge = edge
        if key=='angelfish' and part in ('Dorsal','Anal'):
            # 这两片鳍从短棘一路长成高帆。扇心投影会越过前几根，并把峰顶挤进一小段纹理。
            # 让鳍基贴着弯曲的背腹线走，在肌肉内留出细分余量。
            height = np.interp(root,x,back if part=='Dorsal' else belly)
            return np.c_[root,height+(12 if part=='Dorsal' else -12),edge]
        if np.ndim(root)==2:
            # 有逐条标注的根和梢时保留各自的走向。共用扇心会把短棘推向中段，或取到另一片腹鳍。
            return np.asarray(np.c_[root,edge],float)
        if len(root)==2:
            upper = part!='Anal'
            y = np.interp(root,x,back if upper else belly)
            root = np.c_[root,y+(.014 if upper else -.014)*length]
        else:
            root = np.reshape(root,(2,2)).astype(float)
    m = root.mean(0)
    d = root[1]-root[0]
    half = np.linalg.norm(d)/2
    d /= 2*half
    n = np.array([-d[1],d[0]])
    tips = np.asarray(edge,float)-m
    if tips.mean(0)@n<0: n *= -1
    # 胸腹鳍的鳍基很短。用垂直于平均鳍条的截线布根，免得末根折回前面。
    if part in ('Pectoral','Pelvic'):
        n = tips.mean(0)/np.linalg.norm(tips.mean(0))
        d = np.array([-n[1],n[0]])
        if (tips[-1]-tips[0])@d<0: d *= -1
    u,v = tips@d,np.maximum(tips@n,1.)
    shear = (u@v)/(v@v)
    side = u-shear*v
    # 扇心在根截面内侧。后掠的长背鳍需要把扇心移近鳍基，给后几根让出角度。
    h = min(.24*length,np.min(half*v/np.maximum(np.abs(side)-half,.001)))
    axis = side*h/(h+v)
    count = 19 if part=='Caudal' else 13 if part in ('Dorsal','Anal') else 9
    # 尾叶最高、最低、最远点，尾叉和背鳍长丝尖端都要命中。其余鳍条逐次补在最大空隙。
    anchors = [axis.min(),axis.max()]
    for arr in (*tips.T,v):
        for i in (arr.argmax(),arr.argmin()):
            if min(abs(axis[i]-a) for a in anchors)>np.ptp(axis)/count*.38: anchors.append(axis[i])
    while len(anchors)<count:
        anchors.sort()
        i = np.argmax(np.diff(anchors))
        anchors.append((anchors[i]+anchors[i+1])/2)
    q = np.array(sorted(anchors))
    if key=='mandarin' and part=='Dorsal':
        # 第一背鳍的长棘两边落差很大。尖端两侧各留一条窄支撑边，避免细分时被短棘拉平。
        i = np.argmin(abs(q-axis[v.argmax()]))
        q = np.sort(np.r_[q,q[i]+.17*(q[[i-1,i+1]]-q[i])])
    # 每根射线取最外侧交点；叉口两边、丝状鳍回折处不沿轮廓等距硬连。
    slope = shear+q/h
    dist = np.zeros_like(q)
    for i in range(len(u)-1):
        pos = (q+slope*v[i]-u[i])
        den = (u[i+1]-u[i])-slope*(v[i+1]-v[i])
        f = pos/np.where(np.abs(den)<1e-9,1e-9,den)
        valid = (f>=-1e-6)&(f<=1+1e-6)
        dist = np.maximum(dist,np.where(valid,v[i]+f*(v[i+1]-v[i]),0))
    if np.any(dist<=0): raise ValueError(f'{key} {part} 鳍条缺少交点')
    base = m+q[:,None]*d
    tip = base+dist[:,None]*(n+slope[:,None]*d)
    if part in ('Dorsal','Anal','Dorsal2'):
        # 扇心用于寻找外缘交点。把首根落回原片的起鳍点，靠前的几根沿肌肉展开，
        # 不改尖端，不动后段短鳍条，避免前半片翘起来或被一刀竖切。
        u = (q-q[0])/(q[-1]-q[0])
        base += (root[0]-base[0])*(1-u[:,None])**2
    return np.c_[base,tip]


def subdivided_rays(key,part):
    """按 Blender 两级细分后的展向曲线取图，控制笼的鳍条仍交给 fin_rays。"""
    path = fin_rays(key,part)
    # 规则四边面上 Catmull-Clark 的极限曲线是均匀三次 B 样条。原笼上直接线性插值，
    # 长短棘相接处会把同一条色带拉出第二片鳍尖。边界绕角后沿第一根和最后一根鳍条折返。
    ends = path[[0,-1]]
    step = ends[:,2:]-ends[:,:2]
    adjacent = np.c_[ends[:,:2]+FIN_ROWS[1]*step,ends[:,:2]+FIN_ROWS[-2]*step]
    padded = np.vstack((adjacent[0],path,adjacent[1]))
    s = np.arange(4)[:,None]/4
    basis = np.hstack(((1-s)**3,3*s**3-6*s*s+4,-3*s**3+3*s*s+3*s+1,s**3))/6
    spans = np.stack([padded[i:i+4] for i in range(len(path)-1)])
    last = (path[-2]+4*path[-1]+adjacent[1])/6
    return np.vstack(((basis@spans).reshape(-1,4),last))


def angel_pelvic():
    """腹鳍各横截面垂直于中线，在两根支撑条间展开薄膜。"""
    plate = PLATES['angelfish']['outline']
    lip = sum(plate[0][1:])/2
    length = plate[-1][0]-plate[0][0]
    t,x,y,width,slope = np.array(ANGEL_PELVIC).T
    offset = (width / np.hypot(1,slope))[:,None]*np.linspace(-.5,.5,4)
    s = (x[:,None]+offset-plate[0][0])/length
    z = (lip-y[:,None]+offset*slope[:,None])/length
    return t,np.stack((s,z),axis=2)


# 侧片宽 720。两根丝从鳃后同一处生出，远侧略短，远端向下探。宽度量垂直于中线的截面。
_PEARL_FEELERS = (
    ((174,346,11),(185,366,9),(203,380,6.5),(225,393,4.2),(261,413,3.2),
     (300,432,2.9),(342,450,2.35),(381,462,1.95),(411,471,1.55),(434,476,.8)),
    ((174,346,11),(185,365,9),(203,377,6.5),(225,385,4.2),(260,402,3.2),
     (300,418,3.0),(348,434,2.5),(401,448,2.15),(448,458,1.8),(496,464,1.45),(525,463,.8)),
)


def pearl_pelvic(side,base):
    """按真实弧长分配鳍权重。前段由腹部承托，向后收成有截面、有弧度的感触丝。"""
    x,y,width = np.array(_PEARL_FEELERS[int(side>0)]).T
    axis = PLATES['pearl']['outline']
    x0,high,low = axis[0]
    length = axis[-1][0]-x0
    s,z = (x-x0)/length,((high+low)*.5-y)/length
    d = np.r_[0,np.cumsum(np.hypot(np.diff(s),np.diff(z)))]
    t = d/d[-1]
    # 根段与实际腹线接合，梢部预留向外展鳍时抬起的高度。
    z += (base-z[0])*np.maximum(0,1-t/.22)**2 - .032*t**1.65
    dx,dz = np.gradient(s),np.gradient(z)
    offsets = (width/length/np.hypot(dx,dz))[:,None]*np.linspace(-.5,.5,4)
    return t,np.stack((s[:,None]-dz[:,None]*offsets,z[:,None]+dx[:,None]*offsets),axis=2)


def refit_fins(name, form, at):
    """原图纵站映到三维截面。尾叶接回尾柄，背腹鳍根埋在肌肉内，两根触丝沿用独立的弯曲控制。"""
    view = PLATES[name]
    x,back,belly = np.array(view['outline'],float).T
    length = x[-1]-x[0]
    lip = (back[0]+belly[0])/2
    target = (LIMITS[name][1]-x[0])/length
    form['ratio'] += .78*np.clip(target-form['ratio'],-.117,.117)
    for part in view['fins']:
        bx,by,tx,ty = fin_rays(name,part).T
        s,z,u,v = (bx-x[0])/length,(lip-by)/length,(tx-x[0])/length,(lip-ty)/length
        _,high,low = np.array([at(t) for t in s]).T
        if part=='Caudal':
            mid = (high+low)/2
            delta = mid-(lip-(np.interp(bx,x,back)+np.interp(bx,x,belly))/2)/length
            z = np.clip(z+delta,low+.006,high-.006)
            u = 1+(u-1)*(form['ratio']-1)/(u.max()-1)
            v += delta
        elif part in ('Pectoral','Pelvic'):
            shift = np.clip(z.mean(),low.mean()+.021,high.mean()-.019)-z.mean()
            if part=='Pelvic': shift = low.mean()+.025-z.mean()
            z += shift
            v += .25*shift
        else:
            # 凸起背线的弦位于肌肉内，整排根只沿高度一起移动，保留扇形次序。
            sign = -1 if part=='Anal' else 1
            shift = min(0,np.min(sign*((low if sign<0 else high)-z))-.013)
            z += sign*shift
        form['fins'][part] = np.round(np.c_[s,z,u,v],6).tolist()
    if name=='angelfish':
        _,sections = angel_pelvic()
        form['fins']['Pelvic'] = np.round(np.c_[sections[0],sections[-1]],6).tolist()
    if name=='pearl':
        base = at(.266)[2]+.019
        _,sections = pearl_pelvic(1,base)
        form['fins']['Pelvic'] = np.round(np.c_[sections[0],sections[-1]],6).tolist()
