"""独立观赏鱼。四种鱼共用整鱼分层和材质烘焙，几何起伏按物种，颜色、透光与反射按花色。"""
import sys
from collections import namedtuple
from pathlib import Path
import numpy as np
from PIL import Image
from eyemap import fade
from objnoise import blend
from ornamental import COATS, FIN_BANDS, wen_domes
from loft import FORM, GILL, STATIONS, latitude, wen_edge, wen_span
from scales import lobes, shingle, soften
from common import box
import portrait
from fin_detail import Rays, fan

W,H = 2048,1024
# 同一行鳞片的间距（体长）、单侧行数。金鱼一行约 26 片，锦鲤约 36 片。
SCALES = {'koi':(.0215,14),'gold':(.037,14),'ranchu':(.041,13)}
Wen = namedtuple('Wen','pad scales gloss shade detail rim')


def fin_rays(name,sway):
    """按每片鳍自己的展向排主条和两级分支，留边沿用相邻鳍条，缩小时不会串到另一片。"""
    t = (np.arange(272,dtype='f')[:,None]-12)/248
    q = (np.arange(1760,dtype='f')[None,:]-16)/1728
    bands = FIN_BANDS[name]
    starts,spans,_ = np.asarray(list(bands.values()),'f').T
    borders = (starts[1:]+starts[:-1]+spans[:-1])/2
    index = np.searchsorted(borders,q)
    part = {key:index==i for i,key in enumerate(bands)}
    p = (q-starts[index])/spans[index]
    layers = []
    for key,(_,_,n) in bands.items():
        cols = part[key][0]
        u = np.clip(p[:,cols],0,1)
        # 轻微弯曲沿膜面延续到分支，边上的鳍条始终紧贴网格。
        u = u+.007*sway[:,cols]*np.sin(np.pi*u)/n
        layers.append(fan(u,t,n,key.removesuffix('2')))
    return t,p,part,Rays(*(np.concatenate(a,axis=1) for a in zip(*layers)))


def fine_fins(name,t,part,rays,film,alpha,pigment):
    """沿原片已有的纹理刻出成束的主条、半透明侧缘和沟底。墨斑遮光，色素不染邻近的薄膜。"""
    w = {'ranchu':.93,'gold':1.,'koi':.89,'guppy':.64}[name]
    paired = part['Pectoral']|part.get('Pectoral2',False)|part['Pelvic']
    amount = w*fade((t-.091)*4)*(1-.165*paired)
    # 鳍上有三种不同的明暗。色素本身、沿鳍条的细亮棱、褶面压在薄膜上的软影。
    clear = 1-pigment
    relief = .024*rays.shaft+.116*rays.fold-.331*rays.groove
    film *= 1+(amount*relief)[...,None]
    # 逆光的银白薄膜带冷色，分叉内的角质细丝则微暖。墨尾只留很细的金棕边。
    if name!='guppy':
        film *= 1-(amount*clear*(1-rays.shaft))[...,None]*np.array([.157,.081,.008],'f')
    keratin = np.array([1,.865,.66],'f') if name!='guppy' else np.array([.87,.96,1],'f')
    glint = amount*rays.gleam*(43+42*clear)
    if name=='guppy':
        # 蓝草的墨点和礼服尾上的红色细丝已经在侧片里。保留它们自己的局部对比，亮棱不穿透墨点。
        face = (part['Caudal']|part['Dorsal'])*fade(t*5)
        glint *= 1-face*fade((96-film.max(-1))/63)
        value = film.mean(-1)
        thread = np.clip(value-box(value,3),-17,17)
        # 草尾要到扇面展开后才逐渐显出更密的细点。近根的蓝灰影若一起压深，会连成伪墨斑。
        spread = np.where(part['Caudal'],fade((t-.31)/.44),1)
        film *= 1+(.0086*face*spread*thread)[...,None]
    film += glint[...,None]*keratin
    # 长尾上的主线在支脉之间保留至末梢。琉金的深色叶有铜色棱，孔雀的草点和尾缘不改色。
    if name in ('gold','guppy'):
        crest = rays.axis*fade((t-.11)*4.5)
        if name=='gold':
            line = (.49+.51*pigment)*crest
            film *= 1-(amount*(.086*rays.fold+.049+.084*rays.groove))[...,None]
            film += (line*amount)[...,None]*np.array([74,58,36],'f')
        else:
            film *= 1-(amount*(.31*crest+.065*rays.groove))[...,None]
    # 骨条能遮光，不能一起降低覆盖率。限于原片有效像素，给外缘留出真实的透水缺口。
    thin = clear*.055*fade((t-.20-.23*paired)*2.6)
    alpha = np.minimum(alpha,1)
    anchor = (.61*rays.shaft+.32*rays.gleam+.16*rays.groove)*(1-.23*paired)
    if name in ('gold','guppy'): anchor = np.maximum(anchor,.73*rays.axis)
    if name in ('gold','koi'):
        # 银白背鳍、臀鳍常落在明亮石景前。主条的青灰芯压在暖色亮棱下，避免棱和膜亮成一片。
        silver = (part['Dorsal']|part['Anal'])*clear*amount
        core = silver*rays.axis
        film *= 1-(.52*core+.22*silver*rays.groove)[...,None]*np.array([1.14,1.,.82],'f')
        # 侧照里相邻的银线和暗缝保留原有对比，红色鳍条只补少量。
        value = film.mean(-1)
        thread = np.clip(value-box(value,4),-20,20)
        film += ((.22*amount+.69*silver)*thread*(part['Dorsal']|part['Anal']))[...,None]
        anchor = np.maximum(anchor,.96*core)
        # 浅膜在米色背景前比水亮，压得太深会变成灰布。墨斑、朱斑和主条不提。
        milk = clear*fade((film.min(-1)-70)/70)*fade((t-.05)*5)*(1-.72*rays.axis)
        film += (np.array([238,231,226],'f')-film)*(.40*milk)[...,None]
    alpha += (1-alpha)*fade(alpha/.48)*anchor
    alpha *= (1-amount*thin*(1-rays.shaft)**2)*rays.edge
    return film,alpha


def wen_regions(s,a):
    """额冠止于反折处，后面立即长鳞。只给边界留一个纹素的抗锯齿，脸侧仍由鳃盖分区。"""
    d = (s-wen_edge(a)).astype('f')
    crown = wen_span(a)
    root = fade(.5+1950*d)
    pad = (1-crown)*fade((.318-s)*21)+crown*(1-root)
    scales = (1-crown)*fade((s-GILL['ranchu']+.012)*30)+crown*root
    gloss = (1-crown)*fade((s-GILL['ranchu']+.02)*22)+crown*root
    # 末瓣挡住的环境光只落在沟底和鳞根，不能沿着整张鳃盖描边。
    shade = crown*(.19*np.exp(-((d-.001)/.0045)**2)+.06*np.exp(-((d-.007)/.012)**2))
    detail = pad*fade((s-.135)*20)*fade((np.cos(a)-.35)*2)
    return Wen(pad,scales,gloss,shade,detail,np.zeros_like(pad))


def bake(name):
    rng = np.random.default_rng(1713)
    def grain(rows,cols,h=752,w=W,source=rng):
        src = source.standard_normal((rows,cols),dtype='f')
        return np.asarray(Image.fromarray(src).resize((w,h),Image.Resampling.BICUBIC))

    y,x = np.ogrid[:752,:W]
    s = (x.astype('f')-24)/1950
    a = latitude((y.astype('f')-376)/360)
    flank = np.cos(a)
    clouds,fleck,grainy = grain(11,22),grain(46,118),grain(440,980)
    koi = name=='koi'
    gold,ranchu = name=='gold',name=='ranchu'
    if gold or ranchu:
        # 吻端的网格绕着嘴收拢，图集里的噪声贴上去会拉成朝嘴汇聚的褶子。头前这一段改按体表的真实位置取样。
        fore,high,out = portrait.face_coords(name,s,a)
        near = np.broadcast_to(fade((.115-s)*14),(752,W))
        spot = .36*fore+.48*high-.80*out,-.80*fore+.60*high,.48*fore+.64*high+.60*out   # 格点斜过来，看不出方格
        clouds,fleck,grainy = [blend(f,*spot,cell,seed,near) for f,cell,seed in ((clouds,.048,3),(fleck,.0095,7),(grainy,.0022,11))]
    start = GILL[name]                                            # 头盖不生鳞，颈背处再往前长一点
    # 前压后的叠瓦鳞：后缘一弯反光，紧贴其后的一线落影，每片的明暗略有出入。
    pitch,rows = SCALES[name]
    _,_,rim,_ = shingle(s+.0016*clouds+.0008*fleck,abs(a)/np.pi+.0035*clouds,start-.06,pitch,rows)
    regions = wen_regions(s,a) if ranchu else None
    scale = regions.scales if ranchu else fade((s-start+.012+(.052*fade((flank-.15)*1.8) if gold else 0))*30)
    scale = scale*fade((1.03-s)*14)*(.55+.45*fade((1.02-abs(flank))*6))
    relief = scale*(.30*(1-rim))+.027*grainy+.068*fleck
    relief = soften(relief)
    # 用造型的背腹线还原眼周高度，让眶缘阴影、眼下浅褶和头瘤随眼位走。
    _,center,radius,z0 = FORM[name][:4]
    station,_,hi,lo = np.asarray(STATIONS[name][::-1],'f').T
    z = (.5*(1+flank)*np.interp(s,station,hi)+.5*(1-flank)*np.interp(s,station,lo)).astype('f')
    dist = np.hypot(s-center,z-z0)/radius
    if ranchu:
        # 额冠至颊垫有细小沟回，眼、唇与鳃盖处淡出。
        pad = regions.pad*fade((s-.004)*60)*fade((flank+1.04)*5)
        pad *= fade((dist-1.1)*1.1)
        # 头瘤是一粒粒紧挨着的泡状肉瘤，额顶细、颊垫粗。瓣面鼓起，瓣缘是半透明的浅色薄边。
        place = [v+.004*clouds for v in (fore,out,high)]
        big = fade((.35-flank)*2)
        _,gap,_,r1 = lobes(place,.034,5)
        _,Gap,_,r2 = lobes(place,.062,8)
        dome = np.sqrt(fade(gap/.42))*(1-.55*r1*r1)*(1-.45*big)+1.7*np.sqrt(fade(Gap/.42))*(1-.55*r2*r2)*(.30+.70*big)
        relief = relief*(1-.85*pad)+1.25*pad*soften(dome)
        head = np.s_[:,:620]
        cap,shadow = wen_domes(fore[head],high[head],out[head])
        relief[head] += 3.1*soften(pad[head]*cap)
        regions.shade[head] += 1.22*pad[head]*soften(shadow)
        # 额顶薄瓣的浅边跟随沟回，和法线读取同一批细胞。保留粗糙表面，不靠提高反光显形。
        regions.rim[head] = pad[head]*fade((high[head]-.048)/.083)*fade(1-gap[head]/.085)
        regions.detail[head] = np.maximum(regions.detail[head],pad[head])
        # 鼻瓣的表面比两颊平滑。保留一层细纹和圆弧，收掉横穿圆瓣的粗折痕。
        _,_,radius,nose = portrait.nose_patch(s[head],fore[head],high[head],out[head])
        relief[head] *= 1-.82*nose
        relief[head] += 2.8*soften(nose*np.maximum(1-radius**2,0))
        regions.shade[head] *= 1-.82*nose
        regions.detail[head] *= 1-.76*nose
    if gold:
        # 鳃弧由控制笼塑形，暗缝只跟随折入的那一列，避免画出第二条线。
        gill = .46*np.exp(-((s-start)/.006)**2)*fade((.73-abs(flank))*4)
        # 前鳃盖骨从眼后折向下颌。细褶沿着骨缘走，颊面不铺躯干的鳞片。
        cheek = np.exp(-((s-.234+.04*flank)/.103)**2-((flank+.22)/.45)**2)
        arc = s-.281+.19*(flank+.04)**2+.002*fleck
        span = fade((.42-flank)*4)*fade((flank+.74)*6)
        seam = np.exp(-(arc/.007)**2)*span
        lip = np.exp(-((arc+.014)/.012)**2)*span
        # 面颊的图集纵向压缩较多，单独采样短斑，避免把反光拉成长条。
        mottling = Image.fromarray(grainy).resize((W//7,376),Image.Resampling.BOX)
        mottling = np.asarray(mottling.resize((W,752),Image.Resampling.BICUBIC),'f')
        pearl = fade(.38+1.55*mottling+.10*fleck+.15*grainy)*cheek
        eye_fold = np.exp(-((dist-1.53+.05*fleck)/.17)**2)*fade((z0-z)*19)
        relief += .35*lip-.31*seam+.12*pearl+.18*eye_fold
    elif ranchu:
        gill = .52*np.exp(-((s-start)/.006)**2)*fade((.72-abs(flank))*4)
    else:
        # 颊面留白，前鳃盖骨向下颌回收。鳃缝跟随控制笼折入处，避免两条鳃线。
        gill = .7*np.exp(-((s-start)/.005)**2)*fade((.83-abs(flank))*6)
        arc = s-.229+.088*(flank+.04)**2+.001*fleck
        lip = np.exp(-((arc+.007)/.008)**2)*fade((.44-flank)*4)*fade((flank+.83)*6)
        socket = fade((1.53-dist)*2.35)
        relief += .43*lip-.24*socket
    relief -= .85*gill
    write_atlas(name,relief,grain,regions,flank,koi_face=(z,dist) if name=='koi' else None)


def pigment_layer(name,body,scales):
    """保留每个花色原有的鳞边反射。压住暗斑的水下灰雾，白鳞和暖色鳞分开校正。"""
    light = body.mean(-1)
    detail = np.clip((light-box(light,4))/35,-1,1).astype('f')
    glint = fade(.21+1.12*detail)
    pearl = fade((light-38)/132)*(.30+.70*fade(1-np.ptp(body,axis=-1)/170))
    goldfish = name in ('gold','ranchu')
    # 鳞缘是两侧都偏暗的窄亮脊。单边明暗差多来自红白斑界，不应在斑界上再画一道反光。
    pad = np.pad(light,2,mode='edge')
    across = np.maximum(pad[2:-2,:-4],pad[2:-2,4:])
    along = np.maximum(pad[:-4,2:-2],pad[4:,2:-2])
    glint *= fade((light-np.minimum(across,along))/22)
    shine = (.016+.074*scales+(.23+.34*scales)*glint)*pearl
    shade = fade((127-light)/104)
    # 冷白池灯下锦鲤的白鳞偏黄，孔雀鱼偏亮，其他鱼保留朱砂和橙红的差别。
    gain = {'koi':(1.066,1.105,1.189),'ranchu':(1.04,1.048,1.115),
            'gold':(.97,.972,1.043),'guppy':(.883,.849,.894)}[name]
    color = body*np.array(gain,'f')*(1-(.085 if name=='ranchu' else .24)*shade[...,None])
    color = light[...,None]+(color-light[...,None])*(1.077 if name!='guppy' else 1.105)
    # 鳞缘之间保留小尺度反差，黑鱼的墨色区域降低暖色反射，不影响相邻银鳞的冷色。
    if name=='gold':
        bronze = fade((125-light)/70)*fade((85-np.ptp(body,axis=-1))/70)
        color *= 1-bronze[...,None]*np.array([.215,.12,.016],'f')
        shine *= 1-.46*bronze
    color *= 1+(.23 if name=='koi' else .186)*detail[...,None]
    if goldfish:
        # 金鱼原片已带鳞缘受光。额头和鳞面用宽反射瓣，只让突出的鳞边保留一丝灯影。
        rough = .78-.048*scales-(.022+.039*scales)*glint+.12*shade
        return color,rough,shine*(.21+.09*scales)
    # 锦鲤的乳白底和孔雀鱼的蓝绿晶片仍需定向反射。把成片的光带收回到独立的鳞缘。
    if name=='koi':
        return color,.77-.052*scales-.078*glint+.08*shade,shine*(.35+.11*scales)
    return color,.775-.065*scales-.105*glint+.09*shade,shine*(.24+.32*scales)


def flank_skin(name,body,color,flank):
    """从侧图中的大面积明暗分出背、腹和色素。输出底色与厚度，实际照明仍由水下材质计算。"""
    r,g,b = body.transpose(2,0,1)
    light = body.mean(-1)
    upper = fade((flank-.09)*1.65)
    lower = fade((.06-flank)*1.40)
    ink = fade((105-light)/70)*fade((98-np.ptp(body,axis=-1))/70)
    warm = fade((r-b-40)/96)
    # 先压低半径大于鳞缘的背部面光，保留鳞缘局部对比。浅色区给缸灯留出余量。
    field = box(light,12)
    pearl = fade((field-108)/85)*(1-warm)
    if name=='gold':
        # 琉金下颌与薄腹透出暖色。墨色的体背保持蓝黑，铜色鳞缘不染到邻近墨斑。
        color *= 1+(warm*(1-ink))[...,None]*np.array([.073,.088,.04],'f')
        color[...,1] += warm*(4+15*lower)
        shade = .185*upper*(1-.53*warm)+.095*upper*ink
        lift = lower*(.126+.29*ink)-.028*(1-ink)
        color[...,2] += 7*lower*ink
        thick = .597+.052*pearl+.092*ink-.075*lower
    elif name=='koi':
        # 池灯下背鳞近乎正对灯板。朱斑的肩部收光，白地留银灰，墨斑不被散射染棕。
        scarlet = warm*fade((r-g-23)/92)
        shade = upper*(.353-.125*scarlet)+.13*ink
        color[...,1] += scarlet*(3+9*lower)
        color[...,2] += 7*lower
        lift = -.023*lower+.157*pearl*(1-upper)+.038
        # 池底的暖反射落在白地，下颌取浅奶油色，背侧朱斑避免再叠一层粉白。
        color *= 1-(upper*scarlet)[...,None]*np.array([-.035,.075,.17],'f')
        color += (pearl*(1-upper))[...,None]*np.array([5,1,0],'f')
        color += np.clip(light-box(light,6),-23,20)[...,None]*.39
        # 芥子底色比朱斑含更多黄，亮鳞下方给琥珀色留一点深度。
        color[...,2] -= 12*warm*(1-scarlet)
        thick = .618+.038*pearl+.11*ink-.07*lower
    else:
        # 孔雀鱼的背部橄榄色很深，鳞片间反射银蓝点光。礼服尾柄的蓝黑不能提成灰色。
        shade = upper*(.406+.082*ink)+.044+.064*ink
        lift = .025*lower*(1-ink)
        # 青蓝反光留在鳞棱，蓝草下腹的银鳞不要在木色背景里一起变成蓝灰。
        color += (lower*(1-ink))[...,None]*np.array([9,4,-2],'f')
        color *= 1-(1-ink)[...,None]*np.array([.012,.046,.025],'f')
        thick = .536+.14*ink+.06*pearl-.066*lower
    color *= (1+lift-shade)[...,None]
    color -= (pearl*np.maximum(box(color.mean(-1),12)-218,0))[...,None]
    # 大片柔光下面仍可辨出鳞片之间的阴影，暗鳞边不跟着亮鳞缘一起被提白。
    color += np.clip(light-field,-23,19)[...,None]*(.44*pearl+.19*ink)[...,None]
    return color,np.clip(thick,.47,.755)


def ranchu_skin(body,color,regions,flank):
    """原图已经带一次顶光。把侧腹的固有色和灯下阴影分开，按组织厚度透光。"""
    lower = fade((.04-flank)*1.32)
    warm = fade((body[...,0]-body[...,2]-32)/108)
    pad = regions.pad
    # 腹部和下颌散射的暖光不同。颊下的橙黄保留下来，浅颊和鼻瓣不过曝。
    belly = lower*(1-pad*(1-warm))
    color = color*(1+belly[...,None]*np.array([.13,.16,.19],'f'))
    color *= 1-(pad*(1-.76*warm))[...,None]*np.array([.135,.158,.066],'f')
    cheek = pad*fade((.28-flank)*2.7)*fade((112-body[...,1])/44)
    color[...,1] += warm*(1+12*lower+12*cheek)
    # 暖鳞的背光面有厚薄差，朝上的鳞面已在原图亮过一次。
    scales = warm*(1-pad)
    color *= 1-(scales*fade((190-body[...,0])/75)*(1-belly))[...,None]*.19
    color[...,0] -= .62*warm*np.maximum(color[...,0]-220,0)
    upper = scales*fade((flank-.23)*2.2)*fade((body[...,0]-167)/51)
    color *= 1-upper[...,None]*np.array([.104,.122,.068],'f')
    # 银鳞最亮处先减去大范围的面光，留住细小的鳞缘。直接截到图集白点会把几片鳞连成一片。
    pearl = (1-warm)*(1-pad)
    color *= 1+(pearl*(fade((body.mean(-1)-110)/88)-.50))[...,None]*.17
    excess = np.maximum(box(color.mean(-1),13)-211,0)
    color -= (pearl*excess)[...,None]
    # 额冠和鼻瓣边缘更容易透光，银鳞遮住一部分入射光。沟底仍有遮挡。
    thick = .60+.05*(1-warm)-.05*lower-.08*regions.pad-.022*regions.rim+.08*regions.shade
    return color,np.clip(thick,.49,.70)


def atlas_normal(relief,fins):
    """各区只用自己的相邻纹素求坡度。薄鳍不能改变背部或眼球保护带的法线。"""
    _,w = fins.shape
    cut = len(relief)
    n = np.zeros((H,W,3),'f')
    n[...,2] = 1
    for area,lift in ((n[:cut],relief),(n[cut:,:w],fins)):
        dv,du = np.gradient(lift)
        area[...,0],area[...,1] = -du,-dv
    n /= np.linalg.norm(n,axis=-1,keepdims=True)
    return Image.fromarray(np.rint(127.5+127.5*n).astype('uint8'))


def write_atlas(name,relief,grain,regions,flank,*,koi_face=None):
    # 只有锦鲤的眼眶、下颌用到纵坐标和眼心距离。孔雀鱼有自己的躯干烘焙入口。
    if name=='koi':
        if koi_face is None: raise ValueError('锦鲤图集缺少头部坐标和眼心距离')
        z,dist = koi_face
    dst = Path(__file__).resolve().parents[2]/'public/assets/models/studio'/('fish_'+name)
    dst.mkdir(parents=True,exist_ok=True)
    fray = grain(36,182,272,1760)
    t,p,part,rays = fin_rays(name,fray)
    ray = rays.shaft
    # 同种的各尾共用一张法线。只保留浅浮雕和主鳍条，不把某一尾的斑块或鳞边刻在其余个体上。
    normal = atlas_normal(relief.astype('f',copy=False),1.06*rays.height+.015*fray)
    normal.save(dst/'normal.png')
    normal.save(dst/'nor.jpg',quality=96,subsampling=0)
    coats = COATS[name]
    size = 2*W,((len(coats)+1)//2)*H
    colors,materials = Image.new('RGBA',size),Image.new('RGB',size)
    s = (np.arange(W,dtype='f')[None,:]-24)/1950
    scales = regions.gloss if regions else fade((s-portrait.GILL[name]+.02)*22)
    for i,coat in enumerate(coats):
        view = portrait.PORTRAITS[name][coat]
        src = portrait.load(view['image'])
        other = portrait.load(view['reverse']['image']) if 'reverse' in view else None
        alb = np.full((H,W,4),255,'uint8')
        orm = np.zeros((H,W,3),'uint8')
        def write(box,color,thick,roughness,shine,alpha=1):
            alb[box][:,:,:3] = np.clip(color,0,255)
            alb[box][:,:,3] = np.clip(alpha*255,0,255)
            for j,value in enumerate((thick,roughness,shine)):
                orm[box][:,:,j] = np.clip(value*255,0,255)

        body = portrait.skin(name,view,src,other)
        color,rough,shine = pigment_layer(name,body,scales)
        if regions:
            color,thick = ranchu_skin(body,color,regions,flank)
            # 保住肉瘤小褶的浅边，减掉原片和缸灯叠加的面光。
            tone = body.mean(-1)
            volume = regions.detail*fade((body[...,0]-body[...,1]-42)/74)
            color *= 1-volume[...,None]*np.array([.010,.115,.23],'f')
            color += (.68*regions.detail*np.clip(tone-box(tone,6),-24,24))[...,None]
            color += regions.rim[...,None]*np.array([4,11,11],'f')
            color *= 1-regions.shade[...,None]
            shine *= 1-regions.shade
        else:
            color,thick = flank_skin(name,body,color,flank)
        body = portrait.mix(color,[72,27,25],fade((.001-s)*310))
        if name=='koi':
            # 唇缘贴一层柔粉色，唇后留一线阴影。只沿口环给色，不抹去鼻梁的朱斑。
            margin = fade((.025-s)/.015)
            fold = np.exp(-((s-.014)/.0045)**2)
            body = portrait.mix(body,[220,161,152],.61*margin*fade((s+.002)/.003))
            body *= 1-(.13*fold)[...,None]
            # 侧面图里鳃盖和下颌都有一圈冷色暗部。鼻梁仍吃到顶光，不能给半张脸统一提白。
            cheek = fade((.281-s)*19)*fade((s-.006)*38)
            chin = fade((.004-z)*19)*cheek
            socket = fade((2.19-dist)*1.04)*fade((.057-z)*16)
            rim = fade((-.72-flank)*3.7)*cheek
            body *= 1-(.105*chin+.22*socket+.20*rim)[...,None]*np.array([.92,1,1.10],'f')
            ivory = cheek*fade((.03-z)*43)*(1-rim)
            body += ivory[...,None]*np.array([22,9,-8],'f')
            # 白地的下颌和腹缘混有原片的冷色反光，叠上池灯会连成一道蓝边。蓝高出红的部分收回大半。
            cold = np.maximum(body[...,2]-body[...,0],0)*fade((.10-flank)*2.2)
            body += cold[...,None]*np.array([.42,.16,-.46],'f')
            # 口角斜着朝腹面内折；须根复用这一小片上唇的暖粉色。
            corner = fold*fade((.6-abs(flank+.17))*2)
            body *= 1-(.34*corner)[...,None]*np.array([.78,1,1.12],'f')
        if name=='gold' and coat=='墨':
            # 原片唇下有两块灯斑，墨色嘴边会读成白漆。按周围的墨色压回去，下颌的浅褶只留一半。
            tone = body.mean(-1)
            mouth = fade((.112-s)*22)*fade((tone-42)/50)
            body *= 1-(.62*mouth)[...,None]*np.array([.93,.97,1.05],'f')
        write(np.s_[:752,:],body,thick,rough,shine)
        film,opacity,pigment = portrait.fins(name,coat,view,src,t,p,part,ray,fray,other)
        film,opacity = fine_fins(name,t,part,rays,film,opacity,pigment)
        write(np.s_[752:,:1760],film,.105+.32*ray+.28*pigment,.43,.044,opacity)
        iris,pupil = portrait.iris(src,view['eye'],detail=name in ('koi','guppy'))
        # 上仰的眼面会接住顶灯。让虹膜散射，窄高光留给外面的角膜。
        tint = {'ranchu':(.79,.71,.59),'gold':(.79,.75,.72),'koi':(.86,.86,.90),'guppy':(.73,.75,.80)}
        iris *= np.array(tint[name],'f')
        write(np.s_[752:,1760:],iris,pupil,.74,.014*pupil)
        cell,mat = Image.fromarray(alb),Image.fromarray(orm)
        if not i:
            cell.save(dst/'color.png')
            mat.save(dst/'material.png')
        at = (i%2*W,i//2*H)
        colors.paste(cell,at)
        materials.paste(mat,at)
    colors.save(dst/'alb.webp',quality=95,exact=True)
    materials.save(dst/'orm.jpg',quality=95,subsampling=0)
    print(name,coats)


if __name__=='__main__':
    bake(sys.argv[1])
