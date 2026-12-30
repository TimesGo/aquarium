"""把整鱼素材分到独立模型的皮肤、活动鳍与转动的虹膜。坐标和素材来源见 portrait_points.py、sources.json。"""
import numpy as np
from PIL import Image

from common import HERE, box, fill, sample
from eyemap import fade
from fins import projection, rod_ribs
from loft import FORM, FRAMES, GILL, STATIONS, latitude, wen_edge, wen_span
from ornamental import NOSE_CENTER, NOSE_RADII
from portrait_face import FACE, HALF_EYES
from portrait_points import FAR_MARKS, PORTRAITS, VIEWS, WEN_NOSE, WEN_OBLIQUE, WEN_RIM

ROOT = HERE/'refs/portraits'


def inputs(name):
    """增量构建只追踪这个鱼种实际读取的原图。"""
    for view in PORTRAITS[name].values():
        yield ROOT/(view['image']+'-views.webp')
        if 'snout' in view: yield ROOT/(view['snout'][0]+'.webp')
        for side in (view,view.get('reverse'),view.get('top')):
            if not side: continue
            yield ROOT/(side['image']+'.webp')
            if 'clean' in side: yield ROOT/(side['clean'][0]+'.webp')


def load(key,folder=ROOT):
    with Image.open(folder/(key+'.webp')) as src:
        rgba = np.asarray(src.convert('RGBA'),'f')
    # 透明轮廓外可以是任意颜色。先预乘再插值，避免黑底或白边渗入半透明鳍梢。
    rgba[...,3] /= 255
    rgba[...,:3] *= rgba[...,3:]
    return rgba


def lookup(src,x,y,width=1344,*,filter_rays=False):
    scale = src.shape[1]/width
    x,y = x*scale,y*scale
    if filter_rays:
        # 鳍梢外缘比图集中的同一行长得多。按局部投影面积在条间取三点、条上取两点，
        # 在预乘空间做平均，避免细鳍条缩小后变成交错的菱形亮斑。
        xt,xp = np.gradient(x)
        yt,yp = np.gradient(y)
        rgba = np.zeros((*x.shape,4),'f')
        for u in (-1/3,0,1/3):
            for v in (-.25,.25):
                rgba += sample(src,x+u*xp+v*xt,y+u*yp+v*yt)
        rgba /= 6
    else:
        rgba = sample(src,x,y)
    alpha = rgba[...,3]
    rgb = rgba[...,:3]/np.maximum(.001,alpha[...,None])
    # 取样点落到鳍条之间的裂口时，补边只给缩小时的颜色过滤用，不改变透明度。
    if (alpha<.05).any(): rgb = fill(rgb,alpha>=.05)
    return rgb,alpha


def mix(a,b,w):
    return a+(b-a)*w[...,None]


def interp(x,knots,values):
    return np.interp(x,knots,values).astype('f')


def face_coords(name,s,a):
    """在网格量得的纵站和绕身角度之间插值，返回前后、高度和左右坐标。"""
    def hat(q,knots):
        return np.stack([interp(q,knots,e) for e in np.eye(len(knots))])
    rows = FACE[name]
    along = hat(s[0],[row[0] for row in rows])
    turn = hat(np.abs(a[:,0]),np.linspace(0,np.pi,10))
    fore,high,out = [turn.T@(np.array([row[c] for row in rows],'f').T/1000)@along for c in (1,2,3)]
    return fore,high,out*np.sign(a)


def wen_projection(view,s,a,x,stations,marks,top=False):
    """把俯视和侧面各自的肉瘤边缘钉在同一圈顶点上。只改变取样位置，保留原片的分界。"""
    rim = WEN_RIM[view['image'].removesuffix('-reverse')][int(top)]
    edge = wen_edge(a)
    target = interp(abs(a),np.arange(len(rim))*np.pi/16,rim)
    shift = target-interp(edge,stations,marks)
    # 侧面越靠近颊垫，后面留给第一排鳞的空间越窄。鳃缝仍留在原片标定处。
    span = .103 if top else np.where(s>edge,np.minimum(GILL['ranchu']-edge,.103),.103)
    influence = fade(1-abs(s-edge)/span)*wen_span(a)
    return (x+shift*influence).astype('f')


def flank(name,view,src,s,a):
    """用吻、眼、鳃缝、尾柄标定体长。两条轮廓之间按绕身角度投影，眼周改按网格上的眼径取样。"""
    _,eye,rad,height = FORM[name][:4]
    ex,ey,iris,_ = view['eye']
    axis,back,belly = np.asarray(view['outline'],'f').T
    stations,marks = [0,eye,GILL[name],1],[axis[0],ex,view['gill'],axis[-1]]
    x = interp(s,stations,marks)
    if name=='ranchu': x = wen_projection(view,s,a,x,stations,marks)
    top,bottom = interp(x,axis,back),interp(x,axis,belly)
    # 背腹留少量圆弧长度，防止轮廓处的一个像素铺成宽条。
    v = .483*(1-np.cos(a))+.034*a/np.pi
    y = top+(bottom-top)*(.009+.982*v)
    stations,_,hi,lo = np.asarray(STATIONS[name][::-1],'f').T
    z = interp(s,stations,hi)*(.5+.5*np.cos(a))+interp(s,stations,lo)*(.5-.5*np.cos(a))
    # 唇的纵站是特意展开的贴图位置。按真实体表把脸侧的鼻孔、颊斑和唇角接回眼眶。
    face = slice(None,398)
    front,real_z,_ = face_coords(name,s[:,face],a)
    f = fade((eye+.02-s[:,face])/.055)
    z[:,face] += (real_z-z[:,face])*f
    px = ex+(front-eye)*(axis[-1]-axis[0])
    py = ey+(height-real_z)*(axis[-1]-axis[0])
    x = np.broadcast_to(x,y.shape).copy()
    x[:,face] += (np.maximum(axis[0],px)-x[:,face])*f
    y[:,face] += (py-y[:,face])*f
    u,w = (s-eye)/rad,(height-z)/rad
    r = np.hypot(u,w)
    lock = fade((2.4-r)/1.3)
    x = x+(ex+u*iris-x)*lock
    y = y+(ey+w*iris-y)*lock
    # 取外眶皮肤填眼底，瞳孔和虹膜只出现于独立眼球上，转眼时不露出原图的第二只眼睛。
    radial = np.maximum(1,iris*1.05/np.maximum(.01,np.hypot(x-ex,y-ey)))
    x,y = ex+(x-ex)*radial,ey+(y-ey)*radial
    rgb,_ = lookup(src,x,y)
    if 'clean' in view:
        key,l,t,h,b = view['clean']
        cols = ((x>l)&(x<h)).any(0)
        xx,yy = x[:,cols],y[:,cols]
        patch,alpha = lookup(load(key),xx,yy)
        m = fade(np.minimum(np.minimum(xx-l,h-xx),np.minimum(yy-t,b-yy))/21)
        rgb[:,cols] = mix(rgb[:,cols],patch,m*alpha)
    return rgb


def back(name,view,sheet,s,angle,base):
    """沿吻、眼、鳃、肩、尾柄取俯视图。立起的背鳍由独立模型绘制，避开原图中的倒影和遮挡。"""
    eye = FORM[name][1]
    marks = FAR_MARKS.get(view['image'])
    if marks:
        match = interp(s,*np.asarray(marks,'f').T)
        # 红白锦鲤反侧的腰斑较宽，分摊到整个背弧，避免把一排鳞缘拉成长斜纹。
        weight = fade((.34-angle)/.97) if name=='koi' else fade(-angle/.49)
        s = s+weight*(match-s)
    if 'top' in view:
        plan = view['top']
        axis,left,right = np.asarray(plan['outline'],'f').T
        stations,px = np.asarray(plan['stations'],'f').T
        stations[1:3] = eye,GILL[name]
        x = interp(s,stations,px)
        src,width,end = load(plan['image']),1344,1.07
    else:
        _,points = VIEWS[view['image']]
        axis,left,right = np.asarray(points,'f').T
        shoulder = {'guppy':.38,'koi':.45,'ranchu':.55,'gold':.52}[name]
        stations = [0,eye,GILL[name],shoulder,1]
        x = interp(s,stations,axis)
        if name=='ranchu': x = wen_projection(view,s,angle,x,stations,axis,top=True)
        src,width = sheet,720
        end = {'guppy':.48,'koi':.38,'ranchu':.95,'gold':.365}[name]
    lo,hi = interp(x,axis,left),interp(x,axis,right)
    y = (lo+hi)*.5+(hi-lo)*.46*np.sin(angle)
    if name=='ranchu':
        # 额冠上方比椭圆截面平宽。按网格的实际半宽展开两瓣，离开冠顶即交还侧照。
        head = s[0]<.235
        fore,z,out = face_coords(name,s[:,head],angle)
        crown = fade((.134-np.abs(out))/.050)*fade((z-.116)/.060)*fade((.235-s[:,head])/.054)
        # 让出眼眶后，额侧也落入冠顶的半宽之内。绕身超过 45° 时完全交还侧照，
        # 以免把俯视原片里的眼缘再投一次到眉瓣上。
        crown *= fade((np.pi/4-np.abs(angle))/.21)
        length = axis[-1]-axis[0]
        x[:,head] += crown*length*(fore-s[:,head])
        y[:,head] += crown*((lo[:,head]+hi[:,head])*.5+.90*length*out-y[:,head])
    dorsal,opacity = lookup(src,x,y,width)
    # 避开俯视图里两侧露出的眼睛。侧斑和背斑的边缘沿鳞纹相接，不做水平直切。
    # 原图的鳞片纹理决定拼接线的局部弯曲。两侧斑纹不一致时让靠近中线的斑逐渐收尖。
    light = (dorsal+base).mean(-1)
    rim = np.clip((light-box(light,5))/74,-.5,.5)
    wave = .09*np.sin(53*s+1.3*np.sin(19*s)+angle)+.045*rim
    edge = (.54+(.11+wave)*fade((s-.19)*9)-np.abs(angle))/.35
    pigment = (dorsal[...,0]-dorsal[...,1]-base[...,0]+base[...,1])/255
    w = fade(edge+.32*pigment)*fade((end-s)*9)*opacity
    if name=='ranchu':
        # 俯视图的外瓣自带一片侧影。只按邻近侧照补回大范围的暗部，留下瓣缘的细纹。
        side = fade((np.abs(out)-.034)/.047)
        shade = box(base[:,head]-dorsal[:,head],11)
        dorsal[:,head] += (.82*side*crown)[...,None]*np.clip(shade,0,70)
        w[:,head] = np.maximum(w[:,head],crown*opacity[:,head])
    return mix(base,dorsal,w)


def nose_patch(s,fore,z,out):
    """按塑形用的鼻瓣椭球展开正面。色素和凹凸共用边缘，颊褶不能伸到瓣面上。"""
    x = (np.abs(out)-NOSE_CENTER[1])/NOSE_RADII[1]
    y = (NOSE_CENTER[2]-z)/NOSE_RADII[2]
    side = (fore-NOSE_CENTER[0])/NOSE_RADII[0]
    # 从眶下往唇角收，正面的瓣缘向下包过折口，侧面留给斜照。
    x = x+.12*fade(-y)
    r = np.hypot(x,y)
    face = fade((.70-side)/.77)*fade((s-.012)/.006)
    return x,y,r,face*fade((1.15-r)/.28)


def ranchu_front(view,sheet,s,a,fore,z,out,base):
    """兰寿正面图按两眼定位颊垫和额冠。鼻瓣在口角外，不能跟着唇线向两边拉长。"""
    (left,right,eye_y,lip,_,_,_),_ = VIEWS[view['image']]
    half = HALF_EYES['ranchu']
    scale = (right-left)*.5/half
    eye = FORM['ranchu'][3]
    r = np.abs(out)
    # 两侧鼻孔、鼻瓣和下颊直接按真实高度取色。只有活动嘴唇本身另按唇线投影。
    x = (left+right)*.5+out*scale*(1+.07*fade((.123-r)/.044))
    # 正面图上肉瘤的顶点低于后面的背峰。按它与眼线的高度差投到向前的冠瓣上。
    forehead = fade((z-.086)/.058)
    dome_scale = (eye_y-view['front_wen'])/(.244-eye)
    y = eye_y+(eye-z)*(scale*1.05+(dome_scale-scale*1.05)*forehead)
    y += (lip-eye_y-.042*scale)*fade((.021-z)/.078)*fade((.122-r)/.063)
    # 口角到颊垫之间的皮肤在正面几乎侧立。沿口腔网格的同心环取上下唇，
    # 让唇缘随着开口运动，避免把正面的下唇一直拉到下巴。
    radius = np.clip(s/.015,0,1)
    mouth = fade((.022-s)/.015)
    turn = np.cos(a)
    lip_x = (left+right)*.5+np.sin(a)*(18+radius*8)
    lip_y = lip-1+5*(1-turn**2)-turn*(4+radius*10)
    x += mouth*(lip_x-x)
    y += mouth*(lip_y-y)
    color,alpha = lookup(sheet,x,y,720)
    # 投到两眼前方和下颊，贴近眼球时收回侧图。冠顶在向上转折之前交给俯视图。
    orbit = np.hypot((r-half)*1.4,z-eye)
    mask = fade((.111-fore)/.072)*fade((.176-r)/.046)
    crown = forehead*fade((.138-r)/.050)*fade((.183-fore)/.065)
    mask = np.maximum(mask,crown)*fade((orbit-.039)/.024)*fade((.240-z)/.035)
    skin = mix(base,color,alpha*mask)

    # 鼻瓣外侧从正面看只有一条窄边。用同尾右下角斜照，把鼻瓣外缘和颊根接到眼前。
    (ex,ey),(nx,ny),top = WEN_OBLIQUE[view['image']]
    axis = FORM['ranchu'][1]
    # 鼻瓣朝前，眼后沿颞骨转向背部。以眼心为原点，用鼻瓣中心校正斜面缩短的距离。
    k = (ex-nx)/(.76*(axis-.028)+.65*(half-.109))
    u = ex+k*(.76*(fore-axis)+.65*(r-half))
    v = ey+(eye-z)*np.where(z>eye,(ey-top)/(.248-eye),(ny-ey)/(eye-.010))
    patch,opaque = lookup(sheet,u,v,2048)
    # 颊垫鼓起后，颊面和鼻尖可能处在同一纵深。用绕唇的贴图环区分正面与斜面。
    weight = fade((r-.068)/.038)*fade((s-.019)/.020)*fade((.195-fore)/.053)
    weight *= fade((.203-z)/.066)*fade((z+.123)/.047)
    # 绕开斜图里的眼球、口裂和鼻孔，保留独立的虹膜以及正面的成对鼻孔。
    weight *= fade((np.hypot(u-ex,v-ey)-.043*k)/(.016*k))
    weight *= fade((u-nx+36)/31)*fade((orbit-.030)/.023)
    weight *= 1-fade((nx+26-u)/22)*fade((ey+2-v)/15)
    skin = mix(skin,patch,weight*opaque)
    # 鼻瓣比下颊更靠前，按同一椭球的横截面单独展开。沿外弧转向斜面，眼球和唇角留在遮罩外。
    (lx,rx),cy,w,h = WEN_NOSE[view['image']]
    x,y,radius,nose = nose_patch(s,fore,z,out)
    u = np.where(out>0,rx,lx)+np.sign(out)*w*.94*x
    bulb,alpha = lookup(sheet,u,cy+h*.95*y,2048)
    # 原片透光的下缘在园林缸位于背光面，补回橙色并保留从鼻孔向下的色差。
    warmth = fade((y+.88)/1.22)
    bulb *= 1+warmth[...,None]*np.array([.11,.20,-.31],'f')
    bulb *= (1-.15*fade((radius-.69)/.37))[...,None]
    return mix(skin,bulb,nose*alpha)


def front(name,view,sheet,s,a,base):
    """正面原图按瞳心和唇线投到吻端。只取皮肤，避开静态眼球和口裂，张嘴时不露第二张嘴。"""
    (left,right,eye_y,lip,top,bottom,_),_ = VIEWS[view['image']]
    fore,z,out = face_coords(name,s,a)
    if name=='ranchu':
        return ranchu_front(view,sheet,s,a,fore,z,out,base)
    _,eye,radius,high = FORM[name][:4]
    half = HALF_EYES[name]
    middle = (left+right)*.5
    mouth = np.mean(FACE[name][0][2])/1000
    depth = max(row[2] for row in STATIONS[name])-min(row[3] for row in STATIONS[name])
    scale = (bottom-top)/depth
    # 眼口之间比背腹全高更能反映吻部的透视，往额顶逐步回到全高比例。
    bridge = np.clip((lip-eye_y)/(high-mouth),.75*scale,1.6*scale)
    v = (mouth-z)*scale+(scale-bridge)*np.clip(z-mouth,0,max(.001,high-mouth))
    # 生成图的唇角常比模型的宽。把它收回口沿，逐渐过渡到下颌，不把侧面唇缘投到下巴上。
    span = right-left
    margin = fade((.75-np.abs(out/half))*2.6)*fade((.46-np.abs(v)/span)*3.2)
    x = middle+out*span*.5/half*(1+.28*margin)
    y = lip+v+np.tanh(v*.6)*.045*span*margin
    color,alpha = lookup(sheet,x,y,720)
    distance = np.hypot(np.abs(x-middle)-(right-left)*.5,y-eye_y)
    mask = fade((distance/(right-left)-.135)*13)*fade((.83-np.abs(out/half))*3.5)
    mask *= fade((eye+radius-fore)/(radius*1.85))*fade((bottom-y-3)/(.12*span))
    # 吻中央用正面，转到唇角时交还给有鼻孔与色素点的侧面。正投影越靠边缘拉伸越严重。
    mask *= 1-.86*fade((np.abs(out/half)-.115)*5.4)*fade((.123-fore)*17)
    skin = mix(base,color,alpha*mask)
    if 'snout' in view:
        # 锦鲤的实体口须会伸出脸颊。侧图与正面图上静止的口须、嘴角一并换成同尾补绘的下颌。
        key,tip = view['snout']
        u = 92+np.clip(fore,0,.14)*814
        height = interp(u,[92,105,130,188],[18,28,38,54])
        v = tip+np.clip((mouth-z)*590,-height,height)
        chin,opaque = lookup(load(key),u,v)
        cover = fade((.132-fore)*41)*fade((.018-z)*67)
        cover *= fade((np.hypot(s-eye,z-high)/radius-1.16)*1.7)
        # 口沿的窄环仍用正面图的唇色，口腔另有内壁和形态键。
        lip_edge = fade((.017-s)*85)*fade((.49-np.abs(out/half))*6)
        skin = mix(skin,chin,opaque*cover*(1-lip_edge))
    return skin


def skin(name,view,src,other=None):
    s = (np.arange(2048,dtype='f')[None,:]-24)/1950
    a = latitude(np.arange(361,dtype='f')[:,None]/360)
    near = flank(name,view,src,s,a)
    far = flank(name,view['reverse'],other,s,a) if other is not None else near
    # 正反两图必须共享背腹中线。腹部收回同一底色，背部先合拢再补俯视原图。
    weight = .5*fade((.36-np.sin(a))/.36)
    rgb = np.concatenate([mix(far,near,weight)[::-1],mix(near,far,weight)[1:]],axis=0)
    sheet = load(view['image']+'-views')
    angle = latitude(np.arange(-360,361,dtype='f')[:,None]/360)
    dorsal = slice(270,451)
    rgb[dorsal] = back(name,view,sheet,s,angle[dorsal],rgb[dorsal])
    head = slice(None,440)
    rgb[:,head] = front(name,view,sheet,s[:,head],angle,rgb[:,head])
    if name=='guppy':
        # 银鳞和鳃盖在原图里已经很亮，留出缸灯再次照亮的余量。保留橄榄背，下方银蓝色带单独校色。
        rgb *= .93
        if view['image']=='blue-grass':
            band = fade((s-.19)*8)*fade((np.sin(np.abs(angle))-.21)*1.75)
            rgb *= 1+band[...,None]*np.array([-.077,.032,.064],'f')
    elif name in ('gold','ranchu'):
        # 原片的顶光会和缸灯叠加。顺着横截面收掉朝上部分的受光，侧腹不减光。
        upper = fade((np.cos(angle)-.045)*1.55)
        if view['image']=='ryukin-black':
            # 墨琉金的蓝白灯影最明显。只减去大范围的亮色，保住窄鳞缘和鳞间暗缝。
            light = rgb.mean(-1)
            rim = np.clip(light-box(light,11),-12,22)*fade((s-.24)*7)
            rgb -= (rgb-rim[...,None])*upper[...,None]*np.array([.34,.35,.37],'f')
        else:
            rgb *= 1-.105*upper[...,None]
    # 腹缝两侧留与对面连续的纹理，给双线性过滤和远景小图使用。
    return rgb[(np.arange(752)-16)%720]


def iris(src,eye,width=1344,*,detail=False):
    """原图的虹膜内外缘分别贴合梨形瞳孔和圆形角膜。中心不取色，亮点交给实时角膜。"""
    ex,ey,outer,inner = eye
    y,x = np.ogrid[-136:136,-144:144]
    radius = np.maximum(.01,np.hypot(x,y)).astype('f')
    u,v = x/radius,y/radius
    r = radius/114.285
    r /= 1+np.clip((.74-r)/.17,0,1)*(.15*np.maximum(u,0)**3-.05*np.maximum(-v,0)**2)
    # 瞳缘的细金边常常只有原片一个像素宽。把这一个像素留在光圈外，
    # 不让梨形瞳孔的抗锯齿带与缩小后的 mip 吞掉。外缘仍对准原眼睑。
    dist = (interp(r,[0,.525,.62,1],[0,inner-.22,inner+1.45,outer]) if detail
            else interp(r,[0,.53,1],[0,inner+.7,outer]))
    rgb,_ = lookup(src,ex-u*dist,ey+v*dist,width)
    pupil = fade((r-.515)*26)
    # 给瞳孔外围留出原片银边的亮度，虹膜外缘收进眼睑薄影。
    ring = 1+.16*fade((r-.51)*12)-.60*fade((r-.85)/.19)
    if detail:
        # 角向的明暗、断续和颜色取原片。色素颗粒随虹膜运动，固定在色层，不画亮斑。
        core,_ = lookup(src,ex-u*(inner+.65),ey+v*(inner+.65),width)
        bead = np.exp(-((r-.574)/.034)**2)*pupil
        rgb += np.maximum(0,core*1.48-rgb)*bead[...,None]
        rgb += .50*(rgb-box(rgb,2))*pupil[...,None]
    return 2+rgb*(ring*pupil)[...,None],pupil


def membrane(name,view,src,key,p,t):
    """主样本沿建模时的每根鳍条取色。别的花色按各自标点给根和梢分别配准。"""
    title = key.rstrip('2')
    base = PORTRAITS[name][FRAMES[name][0]]
    x,y,tx,ty = projection(name,title,p)
    if view!=base or key=='Pectoral2':
        a = np.array(base['fins'][title],'f')
        b = np.array(view['fins'].get(key,view['fins'][title]),'f')
        if title=='Pectoral' or len(a)!=len(b):
            # 有的胸鳍平伸，有的下垂。用同一侧原片的鳍根、前缘、最长鳍条与后缘。
            along = np.linspace(0,1,len(b))
            x,y,tx,ty = [interp(p,along,c) for c in b.T]
        else:
            # 标点记录鳍条的着色范围，通常位于边缘内侧。只搬相对位移，保留原轮廓精细的弧度。
            q = np.linspace(0,1,257)
            edge = projection(name,title,q)[2:].T
            nearest = np.argmin(np.sum((a[:,None,2:]-edge[None,:,:])**2,axis=2),axis=1)
            dx,dy,du,dv = (interp(p,q[nearest],d) for d in (b-a).T)
            x,y,tx,ty = x+dx,y+dy,tx+du,ty+dv
    return lookup(src,x+(tx-x)*t,y+(ty-y)*t,filter_rays=True)


def fins(name,coat,view,src,t,p,part,ray,fray,other=None):
    rgb = np.empty((*ray.shape,3),'f')
    mask = np.empty_like(ray)
    for key,cols in part.items():
        sel = cols[0]
        u = np.clip(p[:,sel],0,1)
        image = other if key.endswith('2') and other is not None else src
        tint,alpha = membrane(name,view,image,key,u,np.clip(t,0,1))
        if name=='guppy' and key=='Pectoral':
            # 原片的半透明胸鳍透出下面的银鳞，只取亮暗细丝，不能让体纹跟着鳍游走。
            light = tint.mean(-1)
            detail = np.clip(light-box(light,3),-36,36)
            tint = np.array([165,171,168],'f')+detail[...,None]
        rgb[:,sel],mask[:,sel] = tint,alpha
    paired = part['Pectoral']|part['Pelvic']|part.get('Gonopodium',False)
    # 原片给出膜面色素和局部透光，主鳍条仍按模型的鳍条方向起伏。透明区也保留一层薄膜。
    light = rgb.mean(-1)
    detail = np.clip((light-box(light,3))/39,-1,1).astype('f')
    ink = fade((134-rgb.max(-1))/72)
    pigment = np.maximum(ink,fade((np.ptp(rgb,axis=-1)-20)/107))
    # 浅色鳍膜透水，墨斑、色素和从原片读到的银亮鳍条各自遮光，避免白底吃掉黑色。
    # 原片里的细丝和网格主条共同遮光。两叶叠在一起时，丝间还能看见水色。
    fiber = np.clip((light-box(light,8))/32,-1,1)
    alpha = .46+.30*ray+.15*(1-t)+.35*pigment+.31*abs(detail)+.20*abs(fiber)+.012*fray
    # 贴着体表的胸鳍根部含肌束，遮住鱼腹与水的明暗分界。外圈仍保留透明膜。
    if name!='guppy':
        pectoral = part['Pectoral']|part.get('Pectoral2',False)
        muscle = fade((.97-t)*3.8)*fade((t-.015)*6)
        alpha += (.977-alpha)*pectoral*muscle
        alpha *= 1-.41*pectoral*fade((.215-t)*5.6)
    if name=='guppy':
        opacity = .63+.18*ray+.14*(1-t)+.23*abs(detail)+.18*abs(fiber)+.28*ink
        if coat=='蓝草':
            # 透水加上缸灯会把原图的浅银蓝洗成灰白，只补偿背鳍与扇尾，黑点位置和大小取自原图。
            rgb *= 1+(~paired)[...,None]*np.array([-.16,-.069,.035],'f')
            opacity += .058
        else:
            opacity += (.992-opacity)*fade(pigment*1.6)
        # 透明外缘有一层烟银色，逆光下仍能分辨一排短条。绝不把梢间透明缺口填实。
        tip = fade((t-.71)*4)*fade((light-112)/93)*(~paired)
        opacity += (.975-opacity)*tip
        rgb *= (1-.215*tip)[...,None]
        alpha = np.where(paired,.12+.26*ray+.12*detail+.11*part['Gonopodium'],opacity)
    # 墨色不透白，乳白鳍梢比鳍根薄，边缘各条长短不一。
    alpha += (.994-alpha)*ink
    alpha *= (.065+.935*np.sqrt(mask))*fade((1-t-.012*(1-ray)+.004*fray)*79)
    # 同一根鳍条在相邻色素区留下亮边，保留细丝的明暗，不把整片膜提成白纸。
    color = rgb*np.array([.94,.949,1.016],'f')*(1+.024*ray[...,None]+.32*detail[...,None])
    if name in ('ranchu','gold','koi'):
        # 乳白薄膜本身的反射较弱，微小的亮暗差留给真实鳍条和原片纤维。
        color *= (1+.11*ray+.23*detail+.18*fiber)[...,None]
        membrane_loss = (.37,.35,.265) if name=='ranchu' else (.325,.3,.215)
        if name=='koi':
            # 银白单尾由两层膜折光。暖白的胸腹鳍薄而不灰，近根能看见粉色的肌鞘。
            membrane_loss = (.20,.21,.177)
            film = (1-pigment)*paired
            color = mix(color,np.array([242,194,172],'f'),film*(.32+.32*fade((.61-t)*3)))
            alpha += (mask-alpha)*(.19+.19*ray)*(1-pigment)
        color *= 1-(1-pigment)[...,None]*np.array(membrane_loss,'f')
        # 墨尾和五花的深色鳍条保留冷色，只有朱橙色鳍条吸收短波。
        dye = pigment if name=='ranchu' else pigment*fade((rgb[...,0]-rgb[...,2]-12)/55)
        color *= 1-dye[...,None]*np.array([.067,.143,.20],'f')
        # 鳍梢的浅橙仍带色素，条间的淡蓝和白膜不染橙。
        amber = fade((rgb[...,0]-rgb[...,2]-26)/64)*fade((t-.45)*2)
        color *= 1-amber[...,None]*np.array([.07,.126,.165],'f')
        if name=='gold':
            # 仰向灯板的上叶和背鳍，原片里已有一层银灰反射。
            upper = (part['Caudal']|part['Caudal2'])*fade((.54-p)*4)+part['Dorsal']
            color *= 1-(upper*(.20-.13*dye))[...,None]
    else:
        color *= (1+.16*fiber+.15*detail)[...,None]
        color *= 1-(~paired)[...,None]*np.array([.068,.05,.034],'f')
    if name=='guppy':
        # 腹下的短鳍在侧图里大部分被身后的木纹透掉。让三根支撑条连到末梢，隙间保留透明度。
        rod = part['Gonopodium']
        rib = rod_ribs(p)
        along = fade(t*6)*fade((1.02-t)*25)
        silver = np.array([132,130,121],'f')+(63*rib-15*fade((t-.84)*8)+14*detail)[...,None]
        color = mix(color,silver,rod*.87)
        alpha = np.where(rod,np.maximum(alpha*.54,(.25+.70*rib)*along),alpha)
        vane = part['Pelvic']|part['Pectoral']
        alpha += vane*(.9-alpha)*(.34*ray+.11*abs(fiber))*np.sqrt(mask)
    return color,alpha,pigment
