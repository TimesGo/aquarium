"""独立鱼鳍的条、节和条间膜。离线按每片鳍的根梢坐标求颜色、浮雕和覆盖率，鱼游动时跟随原来的 UV。"""
from typing import NamedTuple
import numpy as np
from eyemap import fade


class Rays(NamedTuple):
    shaft: np.ndarray       # 承力主条和分支的投影宽度
    axis: np.ndarray        # 分支间仍可辨认的轴向色素
    gleam: np.ndarray       # 鳍条一侧的浅色细丝
    groove: np.ndarray      # 两片骨条边的暗缝
    fold: np.ndarray        # 相邻主条之间的膜褶，带正负
    height: np.ndarray      # 浅浮雕，沿根梢方向有节
    edge: np.ndarray        # 末端膜缘的覆盖率


# 每片按参考图选择能分辨出的主束数量，不是鳍条解剖计数。体侧银亮的小鱼要留出较宽的透水间隔。
# 顺序为尾、背、臀、胸、腹。脂鳍和细长的触须另走原有形状。
BUNDLES = {
    'cardinal':   (17,10,13,10,7),
    'rummy':      (17,10,12,10,7),
    'angelfish':  (17,24,21,13,1),
    'pearl':      (17,17,26,12,1),
    'panda':      (16,9,7,10,6),
    'bitterling': (18,13,12,11,7),
    'harlequin':  (17,10,10,10,6),
    'tanichthys': (17,9,10,10,6),
    'chromis':    (17,19,13,12,6),
    'ytang':      (16,25,22,13,6),
    'btang':      (17,23,20,14,6),
    'mandarin':   (13,6,8,15,6),
}


def count(name,part):
    if part=='Dorsal2': return 9
    if part=='Adipose': return 0
    return BUNDLES[name.removesuffix('-hen')][('Caudal','Dorsal','Anal','Pectoral','Pelvic').index(part)]


# 三类细尾的丝间距离窄，保留一次分叉可避免几根深色细丝叠成宽线。
FINE = ('tanichthys','harlequin','bitterling','bitterling-hen')


def specimen(key,part,p,t):
    """首段背鳍上，硬棘和后方的分叉软条各用自己的宽度。"""
    spines = {'mandarin':6,'angelfish':8,'pearl':5,'chromis':8,'ytang':6,'btang':7}
    hard = spines.get(key,0) if part=='Dorsal' else 0
    return fan(p,t,count(key,part),part,spines=hard,fine=key in FINE)


def fan(p,t,n,part,*,spines=0,fine=False):
    """p 沿扇面，t 从根到梢。主条两端压住膜缘，内条在不同节位分叉。鳍棘不分叉。"""
    p = np.clip(np.asarray(p,'f'),0,1)
    t = np.clip(np.asarray(t,'f'),0,1)
    if n<=1 or part in ('Adipose','Gonopodium'):
        # 脂鳍、交接器和马甲等鱼的触丝没有辐射状的扇面。
        zero = np.zeros(np.broadcast(p,t).shape,'f')
        return Rays(zero,zero,zero,zero,zero,zero,np.ones_like(zero))
    # 保留一层连续褶面。轻微弓弯同时带动骨条、槽和条间膜，避免颜色和法线各走一条曲线。
    span = p*(n-1)
    turn = np.sin(np.pi*p)
    phase = span+turn*(.115*np.sin(1.67*span+.5)+.105*np.cos(2.31*span-1.6*t)
                       +.16*np.sin(9*p+1.9*t)*np.sin(np.pi*t))
    k = np.rint(phase)
    d = abs(phase-k)
    inner = (k>spines)&(k<n-1)
    start = .32+.105*np.sin(3.61*k+.81)+.04*np.cos(1.58*k)
    # 长软条在近梢再分一对细枝。窄鳍上的像素不够，保留一层支脉。
    fork = fade((t-start)/.455)*inner
    second = fade((t-start-.31)/.38)*inner if part in ('Caudal','Dorsal','Anal') and n>=9 and not fine else 0
    branch = d-.218*fork
    # 有符号的截面距离，保证分叉两侧的亮线都沿相同方向偏移。
    delta = (abs(branch)-.094*second)*np.where((phase<k)^(branch<0),np.float32(-1),np.float32(1))
    off = abs(delta)
    # 宽度按图集上的一个纹素积分，避免细枝落在两列之间时断成一串白点。
    dx = np.abs(np.gradient(p,axis=-1))*(n-1) if p.ndim and p.shape[-1]>1 else 0
    radius = (.142-.038*t-.024*fork-.024*second)*(1+.13*np.sin(5.58*k))
    if fine and part not in ('Pectoral','Pelvic'): radius *= .85-.12*t
    radius = radius*(1+.28*(~inner))
    width = np.sqrt(radius**2+dx**2/6)
    core = np.exp(-(off/width)**2)*radius/width
    # 薄节沿每根条错开，越靠鳍梢越密。条间膜保持光滑，不往水里撒噪点。
    s = t*(10.8+5.1*t+1.05*np.sin(4.7*k))+.36*np.sin(2.57*k)
    joint = np.exp(-((s-np.rint(s))/.122)**2)
    joint *= fade((t-.105)*5.2)*inner
    strength = (.86+.14*np.sin(2.38*k+1.2))*(.28+.72*fade((t-.012)/.27))
    shaft = core*strength*(1-.19*joint)
    # 色素带在分叉之间保留一条越来越细的中心线。斜视时仍能沿主束找到整条鳍的走向。
    r = .113-.042*t
    w = np.sqrt(r*r+dx*dx/6)
    axis = np.exp(-(d/w)**2)*(r/w)*strength*(1-.28*joint)
    # 棱顶窄而偏向一侧，另一边落入软阴影。用对应宽度的像素足迹保留缩小时的平均能量。
    def ridge(pos,size):
        band = np.sqrt((size*radius)**2+dx**2/6)
        return np.exp(-((delta-pos*radius)/band)**2)*size*radius/band
    gleam = (.82*ridge(-.37,.49)+.18*core)*strength*(1-.39*joint)
    groove = strength*(.81*ridge(1.34,.82)+.38*ridge(-1.52,.75)+.31*joint*core)
    fold = (.75*np.cos(2*np.pi*phase)+.25*np.cos(4*np.pi*phase+.25))*fade(t*5)*(1-.54*fork)
    height = .47*shaft+.17*gleam+.24*fold-.085*groove
    # 表皮在相邻鳍条之间稍早收住，末梢仍沿原片透明轮廓退去。
    depth = .027 if part in ('Dorsal','Anal') else .017 if part=='Caudal' else .031
    if spines: depth = np.where(k<=spines,.065,depth).astype('f')
    notch = depth*(.14+.86*fade(off/.20))*(.82+.18*np.cos(phase*2.91))
    edge = fade((1-t-notch+.009)/.019)
    return Rays(*(np.asarray(a,'f') for a in (shaft,axis,gleam,groove,fold,height,edge)))
