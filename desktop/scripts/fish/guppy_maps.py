"""雄孔雀鱼两色共用的鳞面和头部微法线。颜色、虹膜、可动鳍从各自的生成原图取。"""
import numpy as np
from PIL import Image
from eyemap import fade
from loft import GILL, STATIONS, latitude
from objnoise import noise3
from ornamental_maps import write_atlas

W = 2048


def bake():
    rng = np.random.default_rng(2207)
    def grain(rows,cols,h=752,w=W):
        src = rng.standard_normal((rows,cols),dtype='f')
        return np.asarray(Image.fromarray(src).resize((w,h),Image.Resampling.BICUBIC))

    y,x = np.ogrid[:752,:W]
    s = np.broadcast_to((x.astype('f')-24)/1950,(752,W))
    a = np.broadcast_to(latitude((y.astype('f')-376)/360),(752,W))
    flank = np.cos(a)
    station,half,hi,lo = np.asarray(STATIONS['guppy'][::-1],'f').T
    top,low = np.interp(s,station,hi),np.interp(s,station,lo)
    z = (.5*(1+flank)*top+.5*(1-flank)*low).astype('f')
    fleck,dust,pin = grain(44,120),grain(150,410),grain(376,1024)
    # 躯干鳞列细小，从鳃盖后缘起头。头、颊和鳃盖无鳞，另做皮肤颗粒。
    scale = fade((s-.215)*22)*fade((1.02-s)*14)
    # 覆瓦细鳞，体侧一行约 27 片，隔行错半格。露出的圆边朝尾，鳞缘有一线暗缝。
    row = a*11/np.pi+.10*np.sin(9*s)+.05*fleck
    line = np.floor(row); mid = row-line-.5
    cell = (s-.22)*34+.5*(line%2)+1.35*mid*mid+.05*dust
    ridge = cell-np.floor(cell)
    seam = np.exp(-((ridge-.94)/.055)**2)*scale
    cells = (ridge*np.cos(np.pi*mid)**.7*1.5-.75)*scale
    # 鳃盖弧度已在控制笼上，前鳃盖骨在眼后另有一道浅沟。
    arc = s-GILL['guppy']
    gill = np.exp(-(arc/.0045)**2)*fade((.80-abs(flank))*6)
    pre = .55*np.exp(-((s-.163+2.2*(z+.02)**2)/.0055)**2)*fade((.35-flank)*4)*fade((flank+.85)*5)
    # 无鳞的皮（头、颊、鳃盖、喉）是一层细颗粒，高光落在上面碎成砂点，往后渐渐隐到鳞片底下。
    # 在体表三维坐标里取样，吻端周长收窄也不会拉成丝。颜色、粗糙度和反光都跟着同一组颗粒走。
    bare = 1-fade((s-.205+.02*fleck)*6.5)
    skin = np.s_[:,:760]                                         # 0.38 以后 bare 已接近 0，不用算
    y3 = np.interp(s,station,half)*np.sin(a)
    lip = fade((s[skin]-.026*fade(.6-2*flank[skin]))*42)         # 唇的网格向内翻卷，和纵站对不上，颗粒在唇前收掉，下颌收得更早
    grit,sand,blotch = [np.pad(noise3(s[skin],y3[skin],z[skin],cell,seed)*lip,((0,0),(0,W-760))) for cell,seed in ((.0040,3),(.0023,5),(.0150,9))]
    pebble = np.tanh(1.1*grit)*.60+np.tanh(1.1*sand)*.40
    relief = .30*cells-.40*seam+.05*dust+.05*pin-.85*gill-.40*pre+bare*(.50*pebble+.20*blotch)
    write_atlas('guppy',.37*relief,grain,None,flank)


if __name__=='__main__':
    bake()
