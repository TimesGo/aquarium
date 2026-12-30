"""独立原生鱼的多视角投影。只在制图时使用，运行时仍由实体皮肤、眼球和每片鳍各自接光。"""
import numpy as np
import fin_detail
from common import HERE, box
from eyemap import fade
from objnoise import noise3
from portrait import load, lookup, iris, mix, interp
from specimen_form import subdivided_rays
from specimen_points import ANGEL_ANAL_TIPS, ANGEL_FAN, ANGEL_SAIL, ANGEL_THREAD, PLATES, clown_eye

ROOT = HERE/'refs/specimens'


class Specimen:
    def __init__(self,key):
        self.key = key
        self.view = PLATES[key]
        self.side = load(key+'-side',ROOT)
        self.iris,self.pupil = iris(self.side,self.view['eye'],720,detail=key!='angelfish')

    def skin(self,s,a,eye,gill,z=None):
        """沿吻、眼、鳃、尾柄展开。脸侧按真实眼径锁住眼睑，顶面取俯视，吻端取正面。"""
        view = self.view
        es,ez,er = eye
        ex,ey,r,_ = view['eye']
        axis,up,dn = np.array(view['outline'],'f').T
        x = interp(s,[0,es,gill,1],[axis[0],ex,view['gill'],axis[-1]])
        hi,lo = interp(x,axis,up),interp(x,axis,dn)
        b = np.cos(a)
        y = hi+(lo-hi)*(.5-.48*b)
        x = np.broadcast_to(x,y.shape).copy()
        dx = (s-es)/er
        dy = (ez-z)/er if z is not None else (y-ey)/r
        lock = fade((2.2-np.hypot(dx,dy))/1.25)
        x += (ex+dx*r-x)*lock
        y += (ey+dy*r-y)*lock
        skip = np.maximum(1,r*1.07/np.maximum(.001,np.hypot(x-ex,y-ey)))
        x,y = ex+(x-ex)*skip,ey+(y-ey)*skip
        rgb,_ = lookup(self.side,x,y,720)
        # 只替换被挡住的一块，胸鳍摆开时不在鱼皮上留第二把扇。
        left,t,right,bot = view['cover']
        cols = ((x>=left)&(x<=right)).any(0)
        u,v = x[:,cols],y[:,cols]
        clean,alpha = lookup(load(self.key+'-skin',ROOT),u,v,720)
        blend = fade(np.minimum(np.minimum(u-left,right-u),np.minimum(v-t,bot-v))/7)
        rgb[:,cols] = mix(rgb[:,cols],clean,alpha*blend)
        # 沿背部从俯视取色。袒露的颅顶左右对应，中后段避开竖着的背鳍和鳍根阴影。
        sheet = load(self.key+'-views',ROOT)
        rows = b[:,0]>.69
        tx,ty,w = np.array(view['top'],'f').T
        u = tx[0]+(tx[-1]-tx[0])*np.clip(s,0,1)
        offset = np.sin(a[rows])
        free = .39*fade((s-.32)*8)
        across = offset*.85+free*(1-np.abs(offset))
        if self.key=='btang':
            # 俯视图的蓝色椭圆属于侧面。背中线只取两斑之间的深色脊带，
            # 否则转身时体侧斑的上方会再浮出一条相同的浅蓝椭圆。
            across = across+(offset*.37-across)*fade((s-.18)*8)
        elif self.key in ('ytang','mandarin'):
            # 俯视原片里竖鳍在脊背上投下一条影子，实体背鳍已经会投影，取两旁的净色。
            seam_width = fade((s-.24)*9)*fade((.96-s)*6)
            across = across+(offset*.47+.48-across)*seam_width
        v = interp(u,tx,ty)+interp(u,tx,w)*across
        top,alpha = lookup(sheet,np.broadcast_to(u,v.shape),v,720)
        seam = fade((b[rows]-.69)/.29)*fade((.995-s)*11)
        seam *= 1-.92*lock[rows]
        rgb[rows] = mix(rgb[rows],top,.91*seam*alpha)
        cx,cy,span,crown,chin,lip = view['front']
        face = s[0]<es
        q = fade((s[:,face]-.002)/es)
        u = cx+span*np.sin(a)*(.35+.45*q)
        gain = .07+.61*q
        v = lip+(cy-lip)*q-b*gain*min(cy-crown,chin-cy)
        # 实体唇自行开合。避开原图的暗口，各取上下唇外的皮肤，再按弧长混合。
        # 直接按纬度正负换行，会从嘴角到面颊切出一道横缝。
        margin = .064*(chin-crown)
        upper,up = lookup(sheet,u,np.minimum(v,lip-margin),720)
        lower,down = lookup(sheet,u,np.maximum(v,lip+margin),720)
        blend = fade(.5+(v-lip)/(2*margin))
        cheeks = mix(upper,lower,blend)
        alpha = up+(down-up)*blend
        strength = .74*(1-q)*fade((s[:,face]+.002)/.016)*(1-lock[:,face])
        rgb[:,face] = mix(rgb[:,face],cheeks,alpha*strength)
        return rgb

    def membrane(self,part,p,t):
        """按原图鳍条取样，在预乘空间缩小；膜、色素与支撑鳍条的透光度分开计算。"""
        if self.key=='angelfish' and part in ANGEL_SAIL:
            left,base,width,height = ANGEL_SAIL[part]
            x,y = left+width*p,base+height*t
            rgb,alpha = lookup(self.side,x,y,720,filter_rays=True)
            return angel_film(part,rgb,alpha,x,y,t)
        path = subdivided_rays(self.key,part)
        q = np.linspace(0,1,len(path))
        x,y,u,v = [interp(p,q,k) for k in path.T]
        sx,sy = x+(u-x)*t,y+(v-y)*t
        rgb,alpha = lookup(self.side,sx,sy,720,filter_rays=True)
        if self.key=='ytang' and part in ('Dorsal','Anal'):
            return gold_film(rgb,alpha,t)
        light = rgb.mean(-1)
        saturated = fade((np.ptp(rgb,axis=-1)-14)/95)
        dark = fade((116-light)/84)
        vein = np.clip((light-box(light,3))/30,-1,1)
        pig = np.maximum(saturated,dark)
        dense = self.key in ('ytang','btang','mandarin')
        rays = fin_detail.specimen(self.key,part,p,t)
        rib = rays.shaft
        # 透明膜在原图上常被填成白色，不能把白底当实色色素。鳍条沿根到梢逐渐纤细。
        if part=='Pectoral':
            # 侧面胸鳍下透出鱼皮。把透出的体色压掉，保留鳍条的明暗和少量固有色。
            if self.key=='mandarin':
                # 从正面图可见胸鳍是一张近透明的折扇，侧面主要看到暗鳍基和膜后的橙蓝体纹。
                root = fade((.44-t)*3.6)
                rgb = np.array([194,185,157],'f')+vein[...,None]*23
                rgb = rgb-root[...,None]*np.array([142,118,62],'f')
            else:
                rgb = 114+.74*(rgb-114)+vein[...,None]*18
            pig = .09*dark+.13*saturated
        elif part=='Caudal':
            pig = np.maximum(pig,.92*fade((.22-t)*8))
        if self.key=='cardinal' and part!='Pectoral':
            rgb += np.clip(light-box(light,6),-16,16)[...,None]*3.1
            vein = np.clip(vein*2.3,-1,1)
        warm = self.key in fin_detail.FINE
        contrast = .204+.239*abs(vein)+.505*rib+.25*rays.gleam+.151*rays.groove
        if dense and part!='Pectoral': contrast += .18
        if self.key=='angelfish': contrast += .10
        thick = np.clip(.17+.50*pig+.14*abs(vein)-.055*t,.09,.89)
        opacity = np.clip(contrast+(.94-contrast)*pig+.06*(1-t),0,1)*alpha
        rgb = light[...,None]+(rgb-light[...,None])*1.12 if part!='Pectoral' else rgb
        if part=='Pectoral':
            # 侧面能从鳍条之间见到鳃盖，斜面必须辨认出向外划开的扇缘。
            opacity = (.091+.17*pig+.62*rib+.136*abs(vein))*alpha
            if self.key=='angelfish': opacity *= .77
            if self.key=='pearl':
                # 胸鳍的琥珀色从鳃盖后方开始。透明鳍隙仍要露出黑色珠链。
                thread = rays.axis*fade((t-.04)*4)
                rgb = mix(rgb,np.array([194,143,84],'f'),.60*thread)
                opacity += (alpha-opacity)*.57*thread
            if self.key=='ytang':
                rgb = mix(rgb,np.array([183,130,15],'f'),.65*rays.axis)
                opacity += (alpha-opacity)*rays.axis*.68
            if self.key=='btang': rgb *= np.array([.65,.72,.70],'f')
            if self.key=='mandarin':
                # 白腹以下这段才是完全露出的膜。透过上半扇能看到回钩纹，骨条从暗肩环向外展开。
                belly = fade((sy-360)/16)
                line = fade((t-.065)*5)*np.maximum(rib,.65*rays.axis)
                rgb = mix(rgb,np.array([223,209,179],'f'),.72*belly)
                rgb *= 1-(.59*line+.31*root)[...,None]
                opacity = alpha*(.046+.053*abs(vein)+.52*belly+.74*root)
                opacity += (alpha-opacity)*.78*line
        rgb *= (1+.348*vein-.108*dark)[...,None]
        if self.key=='ytang' and part=='Caudal':
            # 透过礁缸的蓝色背景，原图黄色鳍条在近端发暗。给鳍根和鳍条补金色，膜保持透明。
            honey = np.array((250,204,33),'f')
            rgb = mix(rgb,honey,.32+.12*(1-t))
            rgb += (16*rib)[...,None]
        if self.key in ('ytang','btang') and part=='Pectoral':
            # 两种吊的胸鳍从肩胛后缘展开。鳍条在体侧读作暗筋，转正后外缘透水。
            strand = (.72*rib+.28*rays.axis)*fade(t*6)
            tone = (169,113,13) if self.key=='ytang' else (40,58,119)
            rgb = mix(rgb,np.array(tone,'f'),.38*fade((.56-t)*4)+.47*strand)
            if self.key=='ytang':
                # 鳃后短肌鞘接到第一根金棕色硬条。厚度沿鳍面缩小，不能变成整块眉形阴影。
                base = fade((.43-t)*4)
                leading = fade((.19-p)*12)
                rgb = mix(rgb,np.array([171,112,20],'f'),.71*leading)
                rgb = mix(rgb,np.array([222,179,92],'f'),base)
                opacity += (alpha-opacity)*np.maximum(.90*base,.69*leading)
            opacity += (alpha-opacity)*(.16+.55*strand)
        if part in ('Caudal','Anal','Dorsal') and warm:
            # 浅色山石或水面倒影会吞没细鳍梢。鳍条承色，透光的条间膜不一起加厚。
            end = fade((t-.31)/.52)
            shaft = np.maximum(np.minimum(1,1.25*rib),abs(vein)*.48)
            if self.key in ('tanichthys','harlequin'):
                tone = (173,57,30) if self.key=='tanichthys' else (190,76,18)
                # 让开唐鱼背、臀鳍的浅色端斑。
                strength = .58 if part=='Caudal' else .18
                rgb = mix(rgb,np.array(tone,'f'),strength*end*(.23+.77*shaft))
            else:
                # 鳑鲏背鳍和臀鳍保留雄鱼的淡红色素，银色雌鱼只给鳍条压一层暖影。
                tone = (146,106,68) if part=='Caudal' or self.key.endswith('-hen') else (191,75,58)
                rgb = mix(rgb,np.array(tone,'f'),(.21+.35*end)*shaft)
            spine = end*shaft
            opacity += (alpha-opacity)*spine*.95
            rgb *= (1-.19*spine)[...,None]
        # 无色的鳍在明水里靠浅棕色的筋和银亮薄边辨形。深色与高饱和的鳍保留自己的鳍条底色。
        clear = 1-pig
        strength = .76 if dense and part!='Pectoral' else 1
        if warm:
            # 暖色细条本身落在比背景暗的一侧，压暗主线。分支之间的亮膜要足够窄。
            lightness = .049*rays.fold-.36*rib-.093*rays.groove
        else:
            lightness = .098*rays.fold-(.335+.284*clear)*rays.groove-.26*clear*rib
        rgb *= 1+(strength*lightness)[...,None]
        if part!='Adipose':
            # 无色的鳍条一侧有蜂蜜色的毛细纹，另一侧在较冷的透射光里发亮。
            rgb *= 1-(clear*rib)[...,None]*np.array([0,.09,.196],'f')
            thread = np.array([34,25,19] if warm else [56,49,38],'f')
            rgb += ((.66+.34*clear)*rays.gleam)[...,None]*thread
            # 条间保留水色。近体的肌肉、原片实色斑和断续的外缘不一起减薄。
            thin = .12*clear*fade((t-.075)*3.2)
            # 马甲的丝、光鳃鱼的尖角和青麒麟的长棘已由原片裁出，保住不足一根主条宽的游离段。
            fringe = ((self.key=='pearl' and part in ('Anal','Dorsal'))
                      or (self.key=='chromis' and part in ('Caudal','Pelvic'))
                      or (self.key=='mandarin' and part=='Dorsal'))
            if fringe:
                opacity += (alpha-opacity)*fade((t-.76)/.21)*.48
            else:
                opacity *= (1-thin*(1-rib)**2)*rays.edge
        if part=='Caudal':
            # 蓝吊、黄吊的主筋延伸到黄色尾扇边缘，色素集中在轴线上，末梢两旁的分支仍透光。
            if self.key in ('btang','ytang'):
                cord = .42 if self.key=='btang' else .164
                rgb *= 1-(cord*rays.axis)[...,None]*np.array([.97,1.1,.62],'f')
            elif self.key=='angelfish':
                # 原图中的珍珠斑在条间，不按固定网格另排光点。先除掉单根鳍条上的孤亮像素。
                pearls = fade((box(light,3)-184)/30)*fade((t-.36)*4)
                rgb = mix(rgb,np.array([232,235,237],'f'),.71*pearls)
                opacity += (alpha*rays.edge-opacity)*.65*pearls
            elif self.key=='pearl':
                spot = fade((box(light,2)-163)/44)*fade((t-.12)*6)
                rgb = mix(rgb,np.array([226,212,182],'f'),.58*spot)
                opacity += (alpha*rays.edge-opacity)*.81*spot
            elif self.key=='panda':
                # 砂砾缸的沉木明暗反差大，熊猫鼠的金色尾根沿主筋保留一段。
                line = .85*rays.axis*fade((t-.06)*3)
                opacity += (alpha*rays.edge-opacity)*line
                rgb *= (1-.34*line)[...,None]
        if self.key=='panda' and part in ('Pectoral','Pelvic','Anal','Caudal','Adipose'):
            # 暖白鳍膜和亚麻色承力条分开，游到沉木和亮砂前仍看得出扇形。
            shaft = np.maximum(rays.axis,.74*rib)*fade(t*6)
            light_film = fade((light-104)/74)
            rgb = mix(rgb,np.array([207,175,128],'f'),.34*shaft)
            opacity += (alpha*rays.edge-opacity)*(.18*light_film+.47*shaft)
        if part=='Pectoral' and self.key not in ('angelfish','mandarin','ytang','btang'):
            # 侧面照片里胸鳍叠在身上，正面照片才看得清鳍膜的底色。近根有肌鞘，
            # 中段通透，末端只剩分叉的银线，轮廓仍由原片透明度裁出。
            tone = {'panda':(238,213,174),'pearl':(217,169,104),'chromis':(176,212,222),
                    'cardinal':(215,182,159)}.get(self.key,(209,195,164))
            shaft = (.72*rays.axis+.28*rib)*fade((t-.035)*4)
            strand = np.clip(.93*shaft+.51*rays.gleam,0,1)
            film = fade((t-.08)*4)*fade((1.02-t)*12)
            rgb = mix(rgb,np.array(tone,'f'),.34*film+.28*strand)
            rgb *= 1-(.44*rays.groove+.27*shaft)[...,None]
            rgb += (43*rays.gleam+11*vein)[...,None]
            if self.key=='pearl':
                # 琥珀色胸鳍的鳍条背面偏棕色，主筋之间要露出体侧珠纹。
                rgb *= 1-(.21*film+.29*shaft)[...,None]*np.array([.81,1.,1.08],'f')
                opacity *= 1-.26*film*(1-strand)
            if self.key=='panda':
                # 胸鳍前面几根的硬棘接进鳃盖后部的浅色肌肉。
                ray = (.45+.55*fade((.38-p)/.32))*shaft
                rgb *= 1-(.47*ray)[...,None]
                strand = np.maximum(strand,ray)
            opacity += (alpha*rays.edge-opacity)*np.clip(.14*film+.80*strand+.16*abs(vein),0,1)
        if self.key=='btang' and part in ('Dorsal','Anal','Caudal'):
            # 尾扇上下两角各有一段海军蓝镶边，中央黄色一直透到梢部。
            border = fade((115-light)/70)
            if part=='Caudal':
                line = fade((.116-np.minimum(p,1-p))/.067)*fade((t-.24)*2.4)
                border = np.maximum(border,line)
                gold = fade((rgb[...,0]-rgb[...,2]-31)/89)*(1-border)
                rgb = mix(rgb,np.array([251,206,8],'f'),.35*gold)
                opacity += (alpha*rays.edge-opacity)*.46*gold
            rgb = mix(rgb,np.array([14,18,39],'f'),.72*border)
            opacity += (alpha*rays.edge-opacity)*.9*border
        if self.key=='ytang' and part=='Caudal':
            # 尾鳍的条间膜比主筋亮，棱线的明暗要延续到远端。
            line = (.51*rays.axis+.36*rib+.27*rays.groove)*fade(t*6)
            rgb *= 1-line[...,None]*np.array([.23,.36,.44],'f')
            rgb += (26*rays.gleam+12*rays.fold)[...,None]
        if self.key=='mandarin' and part!='Pectoral':
            grey = rgb.mean(-1,keepdims=True)
            rgb = mix(rgb,(grey+1.18*(rgb-grey))*1.26,saturated)
            # 青麒麟橘蓝相间的斑纹斜穿鳍条。沿原片色带的两侧补回明暗，暗线不叠白边。
            rgb *= 1+(.19*vein*fade((t-.03)*4))[...,None]
            # 让钴蓝边和末端的橘色斑块越过浅珊瑚时仍有完整的轮廓。
            edge = fade((t-.64)*3.25)
            rim = edge*fade((rgb[...,2]-rgb[...,0]+19)/76)
            rgb *= 1-rim[...,None]*np.array([.33,.19,.056],'f')
            opacity += (alpha-opacity)*edge*(.66+.27*rib)
            if part=='Pelvic':
                # 腹鳍下缘有一整圈靛蓝绒边。纹理跟随原片的橙蓝条纹，末梢只透一线浅色。
                rim = fade((t-.77)*6.4)*(1-.74*fade((t-.966)*31))
                rgb = mix(rgb,np.array([12,29,53],'f'),.59*rim)
                rgb *= 1+(.16*vein-.15*rays.groove-.19*fade((.44-t)*4))[...,None]
                opacity += (alpha-opacity)*(.54+.35*rim)
        if warm and part in ('Dorsal','Anal','Caudal','Pelvic'):
            # 唐鱼的象牙端斑、鳑鲏的淡粉色膜都在主筋之间。沿原片亮区补回薄膜，
            # 不再只有一排透背景的红刺。亮沙和水面前也能连续认出白梢。
            ivory = fade((light-121)/77)*fade((t-.06)*3.6)
            tip = fade((t-.66)*3.6)
            milky = ivory*(.63+.27*tip)*(.98-.63*rib)
            if self.key.startswith('bitterling'):
                # 雌鱼扇面银白，雄鱼背、臀鳍透出浅鲑红，尾鳍只在根部带一点暖色。
                blush = .84 if self.key=='bitterling' and part in ('Dorsal','Anal') else .12
                target = np.array([241,234,219],'f')-blush*np.array([0,97,76],'f')
            else:
                target = np.array([245,224,183] if self.key=='tanichthys' else [246,219,194],'f')
            rgb = mix(rgb,target,.70*milky)
            # 扇面靠射出的细鳍条撑开，亮边旁留一根连续的阴筋。
            spine = np.maximum(rays.axis,.65*rib)*fade(t*8)
            rgb *= 1-(.28*spine)[...,None]
            rgb += (rays.gleam*37)[...,None]
            opacity += (alpha*rays.edge-opacity)*np.maximum(milky,.69*spine)
            rgb *= 1+(.097*rays.fold-.23*rays.groove)[...,None]*ivory[...,None]
            if part in ('Dorsal','Anal'):
                # 雄鳑鲏的粉色素集中在主条上半段。唐鱼的白帽与三角灯的浅梢沿原图亮区保留。
                shaft = rays.axis*fade((t-.11)*4)
                if self.key=='bitterling':
                    red = fade((t-.23)*2.3)*(.24+.42*shaft+.16*rib)
                    rgb = mix(rgb,np.array([241,80,64],'f'),red)
                    opacity += (alpha*rays.edge-opacity)*red
                elif self.key in ('tanichthys','harlequin'):
                    cap = ivory*tip*(1-.56*shaft)
                    rgb = mix(rgb,np.array([255,244,219],'f'),.58*cap)
                    opacity += (alpha*rays.edge-opacity)*.67*cap
                opacity += (alpha*rays.edge-opacity)*.61*shaft
        if warm and part in ('Pelvic','Pectoral'):
            # 淡色胸腹鳍在浅石前仍需要几根能辨认的主筋。
            cord = .77*rays.axis*fade((t-.09)*4)
            opacity += (alpha*rays.edge-opacity)*cord
            rgb *= 1-(.34*cord)[...,None]
        thick = np.clip(thick+.21*rib,.10,.91)
        mat = np.stack((thick,.55-.12*abs(vein),.025+.07*abs(vein)),-1)
        relief = 1.19*rays.height+.20*vein
        if self.key in ('panda','chromis','rummy','cardinal') and part in ('Dorsal','Pelvic','Caudal','Anal','Adipose'):
            # 透明鳍的前缘与主条有一层乳白色素。只补原图中的亮区，尾柄红斑、黑斑和透明缺口不动。
            zone = fade((light-132)/64)*fade((t-.033)*4.1)
            strength = .42 if self.key=='panda' else .20 if self.key=='rummy' else .16 if self.key=='cardinal' else .30 if self.key=='chromis' else .61
            milk = zone*(.70+.30*fade((t-.67)*4))
            bone = np.clip(.76*rays.axis+.3*rib+.35*rays.gleam,0,1)
            rgb = mix(rgb,np.array([230,225,213],'f'),.42*milk*(1-.81*bone))
            opacity += (alpha*rays.edge-opacity)*milk*(strength+.32*bone)
            if self.key in ('chromis','rummy') and part!='Adipose':
                # 沿透明鳍条的暗面留细筋，避免亮水面和浅沙一起透上来，把扇面洗成一片。
                shaft = fade((t-.04)*5)*clear*rays.axis
                rgb *= 1-(.45*shaft)[...,None]
                opacity += (alpha*rays.edge-opacity)*.78*shaft
            if self.key=='chromis':
                # 薄膜随水色泛青，条间更透，几像素宽时不再是一片实白。
                rgb = rgb*np.array([.74,.98,1.03],'f')
                opacity = opacity*(1-.44*(1-.55*rays.axis))
            if self.key=='rummy':
                # 白膜透出水色，远看才不会压过红头。尾叶的黑斑压实，缩到几像素宽时仍是黑的。
                mark = fade((112-light)/58)*(1-fade((rgb.max(-1)-rgb.min(-1)-40)/50)) if part=='Caudal' else np.zeros_like(light)
                opacity = opacity*(1-.42*(1-mark)*(1-.50*rays.axis))
                opacity += (alpha-opacity)*.80*mark
                rgb = rgb*(1-.42*mark)[...,None]
        if self.key=='cardinal' and part in ('Caudal','Dorsal','Anal'):
            rgb,opacity,mat,relief = cardinal_film(rgb,opacity,mat,relief,alpha,rays,t)
        return np.dstack((rgb,255*opacity)),255*mat,relief


def gold_film(rgb,alpha,t):
    """黄吊背、臀鳍的原片可见整排斜向主筋。按亮暗带做透光和凹凸，鳍缘在棘间连续。"""
    luma = .46*rgb[...,0]+.54*rgb[...,1]
    low = box(luma*alpha,6)/np.maximum(box(alpha,6),.001)
    line = np.clip((luma-low)/24,-1,1)
    # 顶灯下亮带偏柠黄，凹槽为琥珀色。光沿着骨条走，收掉第二组等距刻痕。
    lift = fade((t-.08)*3.3)
    gold = np.array([249,197,12],'f')
    rgb = mix(rgb,gold,.35+.14*(1-lift))
    rgb += line[...,None]*np.array([44,47,29],'f')
    ridge = np.abs(line)
    opacity = alpha*(.86+.083*ridge+.052*(1-lift))
    mat = np.stack((.47+.19*ridge,.54-.12*ridge,.038+.038*ridge),-1)
    return np.dstack((rgb,255*opacity)),255*mat,.52*line


def angel_film(part,rgb,alpha,x,y,t):
    """高帆保留原片中斜穿鳍面的细筋、珠点和棘间缺口，不叠第二套等距条纹。"""
    # 两片高鳍都按根到梢排布，鳍条在图集中沿正对角线延伸。沿条预乘取样，
    # 滤掉会跳的单点，避免横向抹平相邻的暗线。轮廓覆盖率沿用中心像素。
    source = np.pad(np.dstack((rgb*alpha[...,None],alpha)),((1,1),(1,1),(0,0)),mode='edge')
    along = source[:-2,:-2]+2*source[1:-1,1:-1]+source[2:,2:]
    filtered = along[...,:3]/np.maximum(along[...,3:],.001)
    # 臀鳍的后缘横向空间较少，保留部分原始采样，免得次级细条并成一条粗线。
    rgb = .32*rgb+.68*filtered if part=='Anal' else filtered
    light = rgb.mean(-1)
    # 先扣掉宽色带的起伏。亮棱承光，阴面显骨，只有两者之间的薄膜透水。
    low = box(light*alpha,4)/np.maximum(box(alpha,4),.001)
    line = np.clip((light-low)/29,-1,1)
    ridge = np.abs(line)
    ink = fade((156-light)/99)
    honey = fade((rgb[...,0]-rgb[...,2]-4)/46)
    pearl = fade((light-186)/52)
    pigment = np.maximum(ink,.68*honey)
    opacity = .425+.10*(1-t)+.39*ridge+.085*pearl
    opacity += (.97-opacity)*pigment
    rgb = light[...,None]+(rgb-light[...,None])*1.25
    rgb += (12+45*line-9*ink+17*pearl)[...,None]
    # 高帆前侧正迎顶灯，保留琥珀色和梢端的灰阶，腹侧薄扇补回鳍根反射的银蓝。
    if part=='Dorsal':
        leader = fade((712-x-.92*y)/87)*fade((light-58)/56)
        leader *= 1+.60*fade((t-.42)/.39)
        rgb -= leader[...,None]*[18,22,22]
    else:
        base = fade((437-x)/65)*fade((.66-t)/.24)
        rgb += base[...,None]*[31,29,36]
    # 浅银后缘的细棘两侧各有一条深线。缩到图集时显色只在原片暗纹上加强。
    thread = fade((low-116)/54)*fade((low-light-2)/12)
    rgb -= thread[...,None]*[42,49,51]
    coverage = alpha*(opacity+(.94-opacity)*thread)
    if part=='Anal':
        # 尖丝比原片半个像素还窄时，透明度由实体边界给出。只在相应的生长边附近接色。
        edge = PLATES['angelfish']['fins'][part][1]
        for i,tx,ty in ANGEL_ANAL_TIPS:
            bx,by = np.mean(edge[i:i+2],axis=0)
            dx,dy = tx-bx,ty-by
            length = np.hypot(dx,dy)
            along = ((x-bx)*dx+(y-by)*dy)/length
            d = ((x-bx)*dy-(y-by)*dx)/length
            weight = fade((along+5)/7)*fade((7-abs(d))/3)
            glint = np.exp(-((d+.9)/1.1)**2)
            rgb = mix(rgb,np.array([44,51,58],'f')+glint[...,None]*79,weight)
            coverage += (.91+.06*glint-coverage)*weight
    thickness = .15+.42*pigment+.26*ridge+.09*(1-t)
    mat = np.stack((thickness,.57-.14*ridge,.024+.055*ridge),-1)
    return np.dstack((rgb,255*coverage)),255*mat,.41*line+.26*ridge


def angel_pelvic_film(side,p,t):
    """近侧腹鳍保留软条、暗棱和冰蓝反光，原片两丝分开后逐渐换成实体丝的横截面。"""
    u,heights,left,right = np.array(ANGEL_FAN).T
    x = interp(t,u,left)+p*interp(t,u,right-left)
    y = interp(t,u,heights)
    rgb,alpha = lookup(side,x,y,720,filter_rays=True)
    light = rgb.mean(-1)
    line = np.clip((light-box(light,5))/30,-1,1)
    dark = fade((164-light)/90)
    blue = fade((rgb[...,2]-rgb[...,0])/35)
    rgb += line[...,None]*27+blue[...,None]*[-13,9,22]
    fan = fade((.54-t)/.16)
    crest = np.exp(-((p-.39)/.22)**2)
    silk = np.array([198,211,218],'f')+crest[...,None]*[39,36,32]
    rgb = mix(silk,rgb,fan)
    opacity = (.84+.14*crest)*(1-fan)+alpha*(.58+.23*dark+.10*blue+.08*abs(line))*fan
    thick = (.40+.20*crest)*(1-fan)+(.22+.24*dark+.17*blue+.12*abs(line))*fan
    mat = np.stack((thick,.53-.10*crest,.025+.055*crest),-1)
    return np.dstack((rgb,255*opacity)),255*mat,.43*crest*(1-fan)+.34*line*fan


def cardinal_film(rgb,opacity,mat,relief,alpha,rays,t):
    """宝莲灯的透水区沿鳍条滤波。先预乘，保住尾根的红斑，最后再叠加细的主筋和分支。"""
    from cv2 import GaussianBlur, BORDER_REPLICATE
    def smooth(field,width=2.35):
        return GaussianBlur(np.asarray(field,'f'),(0,0),width,sigmaY=3.35,borderType=BORDER_REPLICATE)
    pigment = fade((rgb[...,0]-rgb[...,1]-29)/61)*fade((.46-t)*8)
    cord = smooth(rays.axis,.81)*fade((t-.065)*4.5)
    coat = smooth(opacity)
    layer = smooth(rgb*opacity[...,None])/np.maximum(.001,coat[...,None])
    # 亮边与主筋成对，沿根梢平顺延伸。颜色能划出很细的支撑条，不需要逐点改变厚度。
    side = np.pad(cord,((0,0),(4,0)),mode='edge')[:,:-4]
    layer *= 1-cord[...,None]*np.array([.81,.93,.98],'f')
    layer += side[...,None]*np.array([37,35,31],'f')
    filament = smooth(rays.gleam,.72)
    layer *= 1-(.55*smooth(rays.groove,.78))[...,None]
    layer += filament[...,None]*np.array([79,78,75],'f')
    rgb = mix(layer,rgb,pigment)
    # 条间膜让水色透过来，主筋和尾根红斑保持原来的遮光。整片变实时，远看白鳍会压过身上的蓝带。
    clear = (1-pigment)*(1-.55*np.clip(cord+.5*filament,0,1))
    opacity = np.minimum(alpha,coat+(1-coat)*(.58*cord+.27*filament))*(1-.50*clear)
    mat = smooth(mat)
    relief = smooth(relief)
    return rgb,opacity,mat,relief


def crystal(rgb):
    """宝莲灯蓝带的晶层占比。带子从蓝渐变到青绿，按蓝、绿里较弱的一个减红来认。
    只看蓝减红会漏掉后半条青绿带，着色器随即把它当成普通皮肤，整缸里蓝带就不见了。"""
    return fade((np.minimum(rgb[...,1],rgb[...,2])-rgb[...,0]-10)/36)


# 灯色随造景而异。下表是红、绿、蓝三个底色增益，顶灯衰减、下腹补色、主鳞面的反射比例。
PALETTE = {
    'cardinal':   ((.94,.805,.808),.426,.080,.235),
    'angelfish':  ((1.095,1.105,1.15),.29,.15,.61),
    'pearl':      ((.946,.970,1.088),.36,.12,.39),
    'panda':      ((.780,.792,.869),.397,.079,.162),
    'bitterling': ((.940,.925,.993),.484,.102,.48),
    'harlequin':  ((.804,.786,.852),.32,.105,.315),
    'rummy':      ((.875,.878,.947),.387,.012,.304),
    'tanichthys': ((.831,.78,.827),.56,.014,.295),
    'ytang':      ((1.132,1.064,1.065),.139,.03,.063),
    'btang':      ((.919,.837,.91),.32,.069,.117),
    'chromis':    ((.964,.95,.962),.41,.096,.21),
    'mandarin':   ((.929,.883,.907),.396,.099,.111),
}


def variation(name,c,rgb,old,s,b,clouds):
    """原种的花色各有分区。新鳞纹随分区走，避免把同一条的斑和每条原来的斑叠在一起。"""
    import cv2
    if c and name in ('angelfish','pearl','cardinal'):
        y,x = np.indices(b.shape,dtype='f')
        if name=='angelfish':
            # 三条带的中心、带宽逐尾独立。尾柄、眶缘不动。
            center,rear,offset = ((1,1,0),(.80,1.18,.012),(1.16,.94,-.010),(.92,1.08,.006),(1.05,1,-.004))[c]
            dx = np.zeros_like(s)
            for pos,width,move in [(.50,center,offset),(.76,rear,0)]:
                t = s-pos-move
                dx += ((1/width-1)*t-move)*fade((.14-np.abs(t))/.085)
            x += 1950*dx
        else:
            f = fade((s-.23)*12)*fade((.97-s)*13)*(1-b*b)
            y += np.sign(y-len(y)/2)*(3.2 if name=='pearl' else 2.4)*clouds*f
            x += (10+c*3)*np.sin(15*s+c*3.1)*f
        rgb = cv2.remap(rgb,x,y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
    if name=='panda' and c:
        # 同种个体只差一点冷暖。增益拉大后，浅肉色在缸灯下会变成橙红。
        # 尾柄的宽带、楔尾、垂斑来自不同个体。把该段完整替换，不能在细带旁留一层浅黑宽带。
        rgb = mix(rgb,old,fade((s-.77)*14))
        rgb *= np.array([(1,1,1),(1.04,1.035,1.005),(1.02,1.0,.985),(1.01,1.02,1.045),(1.05,1.025,.985),(1.025,.995,1.01)][c],'f')
    if name=='mandarin' and c:
        # 第二尾沿用同一张原图的回纹，把曲线推弯、错开。两侧起伏各自独立，头和鳃上的圆斑不动。
        y,x = np.indices(b.shape,dtype='f')
        f = fade((s-.29)*9)*fade((.93-s)*14)*(1-b**4)
        y += 46*clouds*f
        x += 58*np.sin(12.5*s+2.7*b+.8)*f
        rgb = cv2.remap(rgb,x.astype('f'),y.astype('f'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        rgb = rgb*np.array([1.05,1.0,.94],'f')
    if name=='pearl' and c:
        stripe = fade((.165-np.abs(b+.06))/.10)*fade((s-.22)*12)
        rgb = mix(rgb,old*np.array([1.04,.88,.91],'f'),stripe*(.44 if c==1 else .64))
    if c and name in ('ytang','btang','harlequin','chromis','tanichthys','rummy'):
        fade_to = {
            'ytang':(1.02,.86,.72),'btang':(1.12,.90,1.03),'harlequin':(.82,.85,.82),
            'chromis':(.95,1.02,.93),'tanichthys':(.95,.985,1.045),'rummy':(1.01,.985,1.0),
        }[name]
        rgb = rgb*np.array(fade_to,'f')
        if name=='tanichthys':
            silver = fade((rgb[...,1]-114)/44)*fade((.5-abs(b-.25))*5)
            rgb = mix(rgb,rgb.mean(-1,keepdims=True)*np.array([.91,1.07,1.11],'f'),silver)
    return rgb


# 每种鱼的细节幅度、吻背提亮、吻尖重铺的范围（淡出处、淡出长度）、腹缘从哪个高度开始重铺。
# 宝莲灯腹侧的银点来自原图，只换掉贴着腹中线的一窄条。
KNIT = {'pearl':(.150,(1,1,1),(.030,.018),-.60), 'panda':(.100,(1.20,1.14,1.05),(.080,.050),-.60),
        'cardinal':(.115,(1.52,1.44,1.38),(.080,.050),-.76),
        'rummy':(.105,(1.26,1.10,1.06),(.080,.050),-.70), 'harlequin':(.110,(1.24,1.18,1.12),(.092,.056),-.70),
        'tanichthys':(.110,(1.30,1.24,1.15),(.088,.054),-.70), 'bitterling':(.100,(1.28,1.25,1.22),(.080,.050),-.70),
        'chromis':(.095,(1.20,1.18,1.15),(.080,.050),-.72), 'ytang':(.050,(1,1,1),(.075,.048),-.74),
        'btang':(.070,(1.06,1.05,1.04),(.078,.050),-.74), 'mandarin':(.080,(1,1,1),(.030,.018),-.88),
        # 神仙鱼只换掉乳白的唇环，躯干和腹缘不动。
        'angelfish':(.050,(1,1,1),(.026,.014),-3)}

LIP = {'harlequin':.62,'tanichthys':.60,'bitterling':.46,'chromis':.58}
# 青麒麟的唇是橘色，只避开最前几列背景，不能退到后面的灰褐皮肤取色。
FRONT = {'mandarin':.0055}

# 上唇翻折的三圈，数值同 tropical_studio.py 的 mouth 前三行。图集横坐标依次为 93、63、48。
LIPS = [(.017,.035,.037,-.033,.013),(.004,.034,.031,-.008,.018),(0,.030,.023,.008,.015)]


def lips(cut,F):
    """唇环在图集和体表上的位置，按 [图集站位, 纵站, 半宽, 上缘, 下缘] 从内到外排。"""
    k,rows = F['mouth'],[]
    for i,((s,w,h,l,_),u) in enumerate(zip(LIPS,(93,63,48))):
        m = (h+l)/2*(1,.7,.3)[i]+cut.get('lip',0)*(0,.4,1)[i]
        r = (h-l)/2*(1,cut.get('round',1.36 if F['eye'][0]>.13 else 1.18),cut.get('gap',.34))[i]
        rows.append([(u-48)/3900,s*k['x'],w*k['y']*(1,.91,.76)[i],(m+r)*k['z']+k['at'],(m-r)*k['z']+k['at']])
    return rows[::-1]


def knit(name,color,detail,s,b,x,y,z,eye):
    """侧面原图在腹缘和吻尖只剩几行像素，铺到图集上成了一排细条。这两处留下低频底色，
    鳞粒和色素点改在体表三维坐标里取样，转到下颌和正面时颗粒大小不变。
    x、y、z 是图集每格在体表上的真实位置，吻端那几列要算到翻折的唇环上。"""
    from cv2 import GaussianBlur, BORDER_REPLICATE
    amount,lift,snout,edge = KNIT[name]
    es,ez,er = eye
    under = fade((edge-b)/.20)
    tip = fade((snout[0]-s)/snout[1])
    w = np.maximum(under,tip)*fade((np.hypot(s-es,z-ez)/er-1.12)*4)*fade((s+.003)*600)
    # 最前几列混进了原图的背景色，底色从稍后的皮肤往前延伸。
    flat = np.broadcast_to(s,b.shape)[0]
    source = color.astype('f').copy()
    front = np.searchsorted(flat,FRONT.get(name,snout[0]*.42))
    source[:,:front] = source[:,front:front+6].mean(1,keepdims=True)
    low = GaussianBlur(source,(0,0),15,borderType=BORDER_REPLICATE)
    if name in LIP:
        # 背中线的底色近黑，整片铺到上唇就成了一顶黑帽。掺入稍靠侧面的皮肤，往后逐渐让回原来的暗背。
        side = low[np.abs(b[:,0]-.34)<.12].mean(0,keepdims=True)
        low = mix(low,side*.86,LIP[name]*fade((b-.18)/.40)*fade((snout[0]*.86-s)/.045))
    grit = np.zeros_like(color[...,0],dtype='f')
    cols = np.flatnonzero(w.max(0)>0)
    part = np.s_[:,cols[0]:cols[-1]+1]
    at = [v[part] for v in np.broadcast_arrays(x,y,z)]
    fine,mid,spot = [noise3(*at,cell,seed) for cell,seed in ((.0034,11),(.0075,12),(.0036,13))]
    grit[part] = .62*np.tanh(1.1*fine)+.38*np.tanh(mid)
    ink = np.zeros_like(grit)
    if name not in ('pearl','ytang','btang','mandarin','angelfish'): ink[part] = fade((spot-.75)*1.1)*fade((b[part]+.35)*2)     # 吻背的黑色素点，下颌没有
    skin = low*(1+amount*grit-.20*ink)[...,None]
    skin *= 1+(tip*fade((b+.35)*1.6))[...,None]*(np.array(lift,'f')-1)
    return mix(color,skin,w),detail+(.42*grit-detail)*w


def material(name,c,photo,old,mat,nor,s,b,clouds,place=None):
    """反光和起伏随鳞走。把形状与原图匹配的高频部分留给法线，削去照片与缸灯叠加的顶光。"""
    base = variation(name,c,photo,old,s,b,clouds)
    gain,top,under,silver = PALETTE[name]
    # 旧网格转印的两侧有独立细节，只在亮度相似的皮肤上取，不能印出第二条色带。
    light = base.mean(-1)
    oldlight = old.mean(-1)
    keep = fade((80-np.abs(light-oldlight))/60)
    detail = np.clip((light-box(light,5))/29,-1,1)
    raised = np.clip(oldlight-box(oldlight,4),-14,14)*keep
    scales = fade((s-.16)*10)*fade((1.01-s)*15)
    edge = fade((detail-.08)*1.6)
    ink = fade((100-light)/83)
    upper,lower = fade((b-.04)*1.54),fade((-.045-b)*1.55)
    warm = fade((base[...,0]-base[...,2]-35)/95)
    tone = 1-top*upper+under*lower-.215*ink+.11*detail
    color = base*np.array(gain,'f')
    color = light[...,None]+1.113*(color-light[...,None])
    color *= tone[...,None]
    color += (.38*raised*scales)[...,None]
    if name=='ytang':
        # 原片亮黄处红通道已接近白点。先按色素浓度把高光压回可表示的范围，
        # 同比收回短波，避免整片鳞在图集压缩前已截成同一种柠檬黄。
        yellow = fade((base[...,0]-base[...,2]-61)/91)
        shoulder = fade((s-.20)*5)
        color[...,0] += 11+18*yellow*upper-12*lower
        color[...,1] += yellow*(9+upper*(14+23*shoulder))
        color[...,2] += 23*lower+yellow*(27+9*upper)
        high = np.maximum(color[...,0]-222,0)
        rolloff = (high-24*np.tanh(high/24))/(222+high)
        color *= (1-yellow*rolloff+.093*detail)[...,None]
        color[...,1] += 4*detail
        # 背缘绿通道不足会读成橙边，与柠檬黄的鳍接不上。
        color[...,1] += np.maximum(.815*color[...,0]-color[...,1],0)*yellow
        color *= (1-.12*fade((.23-s)*7))[...,None]
    if name=='btang':
        color[...,0] += 7*(1-ink)*fade((s-.085)*10)
        # 腹侧原图带一点紫，叠上缸灯会泛粉，把红通道往蓝的一半以下收，绿通道补回一点灰蓝。
        color[...,0] -= np.maximum(color[...,0]-.46*color[...,2]-8,0)*.62*fade((.10-b)*2)*(1-warm)
        color[...,1] += 11*fade((-.30-b)*2)*(1-ink)
        color[...,2] *= 1.035-.083*lower
        color *= (1-.31*ink+.047*detail)[...,None]
    if name=='chromis':
        color *= (1-.16*ink+.13*detail)[...,None]
        color *= 1-lower[...,None]*np.array([.006,.054,.062],'f')
        # 侧上方的鳞片带青蓝。银腹在礁缸里很亮，不补这层颜色，远看就成了一条白鱼。
        color *= 1+fade((b+.62)*1.25)[...,None]*np.array([-.155,.012,.030],'f')
    if name=='mandarin':
        color *= (1-.23*ink+.091*detail)[...,None]
        color *= 1+warm[...,None]*np.array([.064,-.014,-.055],'f')
        # 它总在礁石阴影里活动。橘、青、蓝各自提亮并加浓，墨线不动，远看才分得出回纹。
        vivid = fade((np.ptp(base,axis=-1)-22)/60)*(1-.6*ink)
        grey = color.mean(-1,keepdims=True)
        color = mix(color,(grey+1.24*(color-grey))*1.42,vivid)
    if name in ('harlequin','tanichthys','bitterling','rummy'):
        # 鳞缘的局部亮度来自照片。不把金线上方、楔斑内侧的深鳞也照亮。
        color *= (1+.095*detail-.16*ink)[...,None]
        if name=='bitterling':
            # 鳃后与侧线下的珠光随性别变化，雌鱼腹侧保留银白，背部压去叠加的天光。
            if c: color *= (1+.041*lower+.055*upper)[...,None]
            else: color *= 1+(warm*scales)[...,None]*np.array([.038,-.038,.043],'f')
        elif name=='rummy':
            # 只把鼻端、颊部和鳃后段的红色素加深，透过鳃的鳞光保留。
            mask = fade((.39-s)/.17)*warm
            color *= 1+mask[...,None]*np.array([.13,-.235,-.25],'f')
        elif name=='tanichthys':
            # 纵带的金色来自沿鳞片边缘排列的晶体，暗背和尾柄斑表层均少返光。
            stripe = fade((light-137)/51)*fade((.45-abs(b-.23))/.28)*scales
            color += stripe[...,None]*(np.array([44,31,6],'f') if not c else np.array([26,31,33],'f'))
            # 金线靠上下两条暗边衬出来，隔一臂远看时这点反差还要留得住。
            rim = fade((.105-abs(abs(b-.23)-.27))/.07)*scales*(1-stripe)
            color *= (1-.21*ink-.086*upper**2-.16*rim)[...,None]
    if name=='pearl':
        # 头肩离灯近，尾柄的珠点在同一曝光下会陷进暗部，沿鱼身抵消这段差值。
        color *= (.85+.255*fade((s-.05)/.87)+.087*detail)[...,None]
    if name=='panda':
        # 骨板外缘要压进浅色鳞面，眼带、尾斑另受黑色素遮光。
        color *= (1-.089*fade((.60-s)*7)-.24*ink+.115*detail)[...,None]
    if name in ('btang','ytang'):
        # 尖吻侧照最前面只有几列，黑色口裂和下颌反光被放大。用同一尾眼前的
        # 皮肤接回两侧，留下唇缘褶皱，口内另由网格标记处理。
        # 取一小片皮肤的均色，沿纬向去掉细碎的鳞缘，避免将单片鳞的高光延长到唇尖。
        band = abs(s[0]-.061)<.015
        patch = color[:,band].mean(1,keepdims=True)
        cheek = box(patch, max(1,len(patch)//74)).astype(color.dtype)
        color = mix(color,cheek,fade((.066-s)/.052)*.68)
    if name in KNIT: color,detail = knit(name,color,detail,s,b,*place)
    # 窄高光来自突出的鳞缘，暗斑、黄素和红色素遮住下面的晶层。
    shine = (.021+.066*scales+.35*edge+.08*mat[...,2]/255)*silver*(1-.77*ink)*(1-.41*warm)
    rough = .77-.069*scales-.105*edge+.12*ink
    thick = .67+.065*upper-.068*lower+.118*ink-.029*edge
    if name in ('ytang','angelfish'): thick -= .072
    if name in ('mandarin','btang'): thick += .048
    if name=='cardinal':
        # 宝莲灯的透光倍率接近厚体鱼的三倍，红腹要单独加深。霓虹线留给角度相关的晶层。
        thick = .845+.084*warm+.05*ink-.045*edge
        color *= (1-.043*warm-.081*ink-.139*fade((.30-s)*7))[...,None]
        color *= 1-(upper*(1-warm))[...,None]*np.array([.11,.06,.127],'f')
    dv,du = np.gradient(detail)
    nor[...,0] = nor[...,0]*.33-.46*du
    # 鱼皮用图集的向下 v 轴还原法线，两轴的凸起都取负梯度。
    nor[...,1] = nor[...,1]*.33-.46*dv
    nor[...,2] = 1
    mat[...,0] = 255*np.clip(thick,.43,.96)
    mat[...,1] = 255*rough
    mat[...,2] = 255*shine
    return color,mat,nor


def fins(sample,segments,K):
    """独立鳍共用一张图集，鳍格之间的保护带按相邻鳍格的中点划开。"""
    height = K*272
    span = (np.arange(height,dtype='f')[:,None]+.5-12*K)/(248*K)
    t = np.clip(span,0,1)
    q = (np.arange(1760,dtype='f')[None,:]+.5-16)/1728
    starts,spans = np.array(list(segments.values())).T
    index = np.searchsorted((starts[1:]+starts[:-1]+spans[:-1])/2,q[0])
    color = np.empty((height,1760,4),'f')
    mat = np.empty((height,1760,3),'f')
    relief = np.zeros((height,1760),'f')
    for i,(part,(a,w)) in enumerate(segments.items()):
        cols = index==i
        p = np.clip((q[:,cols]-a)/w,0,1)
        if part=='Pelvic' and sample.key=='pearl':
            # 根部暖橘，细丝中间的亮脊随梢端一起收细。侧缘较透明，避免两根实心发光直线。
            spine = np.exp(-((p-.38)/.19)**2)
            edge = np.sin(np.pi*p)
            tint = mix(np.array([191,88,41],'f'),np.array([158,129,104],'f'),t)
            color[:,cols,:3] = tint+(32*spine-24*(1-edge))[...,None]
            color[:,cols,3] = 137+91*edge+21*spine-30*t**3
            mat[:,cols] = np.stack((112+48*edge-18*t,153-33*spine+7*t,13+9*spine+0*t),-1)
            relief[:,cols] = 1.2*spine+.28*edge
            continue
        if sample.key=='angelfish' and part=='Pelvic':
            color[:,cols],mat[:,cols],relief[:,cols] = angel_pelvic_film(sample.side,*np.broadcast_arrays(p,t))
            continue
        color[:,cols],mat[:,cols],relief[:,cols] = sample.membrane(part,*np.broadcast_arrays(p,t))
        if sample.key=='angelfish' and part=='Caudal':
            # 两根尾丝从最后一排网格向外延伸。色带细尖、中央带一条淡色棱，角外仍留边。
            d = np.minimum(p,1-p)
            weight = fade((.023-d)*99)*fade((span-.949)*26)
            length = np.clip((span-1)*(248*K)/ANGEL_THREAD,0,1)
            silk = np.exp(-((d-.006)/.0038)**2)
            shade = 125+75*silk-18*length
            strand = np.stack((shade+9,shade+5,shade+2,205+31*silk-79*length),axis=-1)
            color[:,cols] = mix(color[:,cols],strand,weight)
    return color,mat,relief


def clown_flank(u,a):
    """实拍白带轮廓逐尾不同。仅转印橙皮的低频色泽与局部鳞纹，不把生成图的白带印到断带上。"""
    from common import fill
    # 生成图的有效体长约 800 像素。先按原图量级分层，再用纹理坐标插值到 4K，避免为六个体重复投影。
    sample = Specimen('clown')
    eye = tuple(q/.78 for q in clown_eye())
    data = sample.skin(u[:,::3]/.78,a[::3],eye,.242/.78)
    r,g,b = data.transpose(2,0,1)
    pigment = fade((r-g-25)/65)*fade((g-b-1)/32)*fade((r-75)/64)
    clean = fill(data,pigment>.55)
    field = np.stack([box(q,7) for q in clean.transpose(2,0,1)],axis=2)
    color = field+(clean-field)*pigment[...,None]
    # 白带边缘和皮肤深褶只影响自己的分区。贴图里的亮缝不再做一圈浮雕。
    small = np.clip((data-field).mean(-1),-15,15)*fade((pigment-.45)*3)
    y,x = np.ogrid[:len(a),:u.shape[1]]
    from common import sample as bilinear
    return bilinear(color,x/3+.5,y/3+.5),bilinear(small,x/3+.5,y/3+.5),sample.iris
