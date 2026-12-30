"""抗闪烁快查：同一口缸，桌面版改前对改后。由 check.py flicker --fast 调用，只作提示，不记验收缓存，不顶替 T6.2。
两边的鱼、镜头和步长逐帧相同，运动带来的变化在两边一样大，相减就抵消，所以不需要网页旧版，也不算光流。
按 16 像素小块比三帧二阶差分的均值：块再大，一条小鱼身上的闪烁就摊薄到看不见。
界线由 2026-12-22 的正反例定：三缸里正常的着色器改动一块都不超，鱼皮亮度逐帧跳 15% 全部抓到。
跳 8% 多半抓不到，那时画面只差约 1 级，肉眼也看不出。
鱼的动作改了，两边内容就对不上，小块不可比，只报全屏统计并注明。"""
import hashlib
import json
from pathlib import Path
import sys
import time
sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
from driver import Browser, Run, Sink, parser, write
from flicker import BATCH, NEW, WARM as FIXED_WARM, cv2, difference, histogram, pose, stats, take
from slot import hold

SEGMENTS = (('cam_hero','fixed'),('cam_hero','orbit'),('cam_oblique_45','fixed'))
WARM, FRAMES = 40, 40
TILE = 16
RATIO, RISE, LEAST = 1.3, 1.0, 2     # 小块均值升到 1.3 倍以上，并且多出 1 级（满程 510）；一段里至少两块才算可疑
STRIP, CROP = 6, 128


def means(d):
    """每个小块二阶差分的均值，边缘按实际面积"""
    h,w = d.shape
    y,x = np.arange(0,h,TILE),np.arange(0,w,TILE)
    total = np.add.reduceat(np.add.reduceat(d,y,axis=0,dtype='i8'),x,axis=1)
    return total/np.outer(np.minimum(h-y,TILE),np.minimum(w-x,TILE))


def suspects(new, old):
    """→ [(小块行, 列, 改前, 改后)]，涨得最多的在前。new、old 是全段平均后的小块均值"""
    hit = (new>old*RATIO)&(new-old>RISE)
    return sorted(((int(y),int(x),float(old[y,x]),float(new[y,x])) for y,x in np.argwhere(hit)),key=lambda t:t[2]-t[3])


def sequence(r, plan, tag):
    """读成片灰度，取同一批帧的鱼、相机和时钟做摘要。"""
    page,frames,digest = r.ev('window.__page'),[],hashlib.sha256()
    for k in range(0,len(plan),BATCH):
        data = r.ev(NEW,[plan[k:k+BATCH],tag])
        digest.update(json.dumps(data).encode())
        frames += [take(f'{page}/{tag}-{i}').reshape(r.h,r.w) for *_,i in data if i>=0]
    return frames,digest.hexdigest()


def record(r, browser, segments=None):
    """开一次页，走完全部机位。→ {段名: dict(tiles, hist, track, frames)}"""
    r.open(browser)
    out = {}
    for cam,kind in segments or SEGMENTS:
        if cam in r.cams:
            tag = f'{cam}-{kind}'
            angles = np.linspace(-5,5,FRAMES) if kind=='orbit' else np.zeros(FRAMES)
            plan = [dict(c=pose(r.cams[cam],angles[max(i,0)]),cut=i==-WARM,i=i) for i in range(-WARM,FRAMES)]
            frames,track = sequence(r,plan,tag)
            tiles,hist = [],0
            for t in zip(frames,frames[1:],frames[2:]):
                d = difference(*t)
                tiles.append(means(d))
                hist = hist+histogram(d)
            out[tag] = dict(tiles=np.stack(tiles),hist=hist,track=track,frames=frames)
    if r.errors: raise RuntimeError('页面报错：'+'；'.join(r.errors[:3]))
    return out


def orbit_grid(frames,box,grid):
    """逐帧看四个方向的采样频率。先裁框再算频谱，采样间距取自原画布。"""
    from tiling import grid_peaks
    size = frames[0].shape[::-1]
    if any(2*g>n for g,n in zip(grid,size)):
        raise ValueError('检查转镜网纹时，实时画布的宽高应各为工作网格的两倍以上')
    x,y,w,h = box
    peaks = [max(grid_peaks(a[y:y+h,x:x+w],size,grid).values()) for a in frames]
    return dict(box=box,frame=int(np.argmax(peaks)),peak=max(peaks),mean=float(np.mean(peaks)))


def orbit(r,browser,cam,boxes):
    """按快查的顺序先定机位，再转过十度。保留网纹峰值附近的连续八帧。"""
    data = record(r,browser,[(cam,'fixed'),(cam,'orbit')])
    seq = data[cam+'-orbit']
    grid = r.ev('[__dt.F.res.value.x,__dt.F.res.value.y]')
    frames = seq['frames']
    rows = [orbit_grid(frames,box,grid) for box in boxes]
    for j,row in enumerate(rows):
        x,y,w,h = row['box']
        start = max(0,min(row['frame']-3,len(frames)-8))
        clip = [a[y:y+h,x:x+w] for a in frames[start:start+8]]
        r.image(f'orbit-{j}',np.vstack([np.hstack(clip[:4]),np.hstack(clip[4:])]))
        row['start'] = start
    report = dict(camera=cam,track=seq['track'],grid=grid,frames=len(frames),boxes=rows,raw=stats(seq['hist']))
    write(r.out/'orbit.json',report)
    print(report,flush=True)
    return data


def strip(path, seq, old, y, x, at):
    """最可疑的小块连续六帧，上改前下改后，放大两倍"""
    at = min(max(at,0),FRAMES-STRIP)
    h,w = seq[0].shape
    top,left = min(max(y*TILE-CROP//2,0),h-CROP),min(max(x*TILE-CROP//2,0),w-CROP)
    rows = [np.concatenate([f[top:top+CROP,left:left+CROP] for f in s[at:at+STRIP]],1) for s in (old,seq)]
    Image.fromarray(cv2.resize(np.concatenate(rows),None,fx=2,fy=2,interpolation=cv2.INTER_NEAREST)).save(path)


def judge(new, old, out=None):
    """→ {段名: dict(passed, comparable, ...)}"""
    result = {}
    for tag,a in new.items():
        b = old[tag]
        same = a['track']==b['track']
        n,o = stats(a['hist']),stats(b['hist'])
        hit = suspects(a['tiles'].mean(0),b['tiles'].mean(0)) if same else []
        row = dict(comparable=same,current=n,baseline=o,passed=len(hit)<LEAST and n['p99']<=o['p99']*RATIO+RISE and n['jump']<=o['jump']*RATIO+.001,tiles=len(hit))
        if hit:
            y,x,was,now = hit[0]
            row['worst'] = dict(x=x*TILE,y=y*TILE,before=round(was,2),after=round(now,2))
            if out is not None:
                rise = a['tiles'][:,y,x]-b['tiles'][:,y,x]
                strip(out/f'{tag}.png',a['frames'],b['frames'],y,x,int(rise.argmax())-1)
                row['worst']['strip'] = str(out/f'{tag}.png')
        result[tag] = row
    return result


def mote_changes(on, off):
    """减掉无微粒的同一帧。在前后帧附近一像素内找对应亮点，正常的亚像素横移不算消失。
    分开统计背景平稳处的突变和微粒自身的总对比度，免得隐去微粒也算改善。"""
    if len(on)!=len(off) or len(on)<2:
        raise ValueError('开关微粒的两段应等长且至少含两帧')
    peak = dict(level=-1)
    signal, jumps = [], []
    for i,(a,b) in enumerate(zip(on,off)):
        delta = cv2.absdiff(a,b)
        signal.append(int(cv2.sumElems(delta)[0]))
        if i:
            up = cv2.subtract(delta,cv2.dilate(prev,None))
            down = cv2.subtract(prev,cv2.dilate(delta,None))
            gap = cv2.max(up,down)
            # 背后有鱼游过或水面高光在跳时，遮挡变化本来就可能令颗粒消失。
            gap[cv2.dilate(cv2.absdiff(b,off[i-1]),None)>3] = 0
            _,level,_,(x,y) = cv2.minMaxLoc(gap)
            if level>peak['level']:
                peak = dict(level=int(level),x=x,y=y,frame=i)
            jumps.append(int((gap>20).sum()))
        prev = delta
    return dict(peak=peak,over20=sum(jumps),contrast=round(float(np.mean(signal)),1))


def motes(r, browser, cam, spot):
    """单独检查快查小块容易漏掉的稀疏微粒。两次回放只切换微粒，检查鱼和时钟逐帧一致。"""
    plan = [dict(c=r.cams[cam],cut=i==-WARM,i=i) for i in range(-WARM,FRAMES)]
    def capture(enabled):
        r.again(browser)
        # 回放器每帧只摆相机。重置之后还要应用该机位的灯光和场景设置。
        r.pose(r.cams[cam])
        n = r.ev("""([on,calib])=>{const m=__dt.tank.group.children.find(o=>o.name==='mote');
            if(calib) __dt.calib(true);
            m.visible=on;return m.geometry.instanceCount}""",[enabled,bool(r.cams[cam].get('calib'))])
        seq,digest = sequence(r,plan,f'mote-{int(enabled)}')
        return seq,(n,digest)
    on,track = capture(True)
    off,check = capture(False)
    r.save()
    if track!=check or r.errors:
        raise RuntimeError(f'微粒回放未对齐或页面报错 {r.errors[:3]}')
    report = mote_changes(on,off)
    peak = report['peak']
    x,y,i = spot or (peak['x'],peak['y'],peak['frame'])
    side = min(48,r.w,r.h)
    x0,y0 = min(max(x-side//2,0),r.w-side),min(max(y-side//2,0),r.h-side)
    at = min(max(i-4,0),FRAMES-8)
    def row(seq):
        return np.hstack([a[y0:y0+side,x0:x0+side] for a in seq[at:at+8]])
    a,b = row(on),row(off)
    strip = np.vstack([a,b,cv2.multiply(cv2.absdiff(a,b),4)])
    r.image('motes',cv2.resize(strip,None,fx=4,fy=4,interpolation=cv2.INTER_NEAREST))
    report.update(count=track[0],track=track[1],camera=cam,spot=[x,y,i],start=at,frames=FRAMES)
    write(r.out/'motes.json',report)
    print(report,flush=True)


def fixed_histograms(seq):
    """终验的两个固定段共用同一段回放，60 帧时先保存前 58 组的累计值。"""
    hist = np.zeros(511,'i8')
    result = {}
    for n,triple in enumerate(zip(seq,seq[1:],seq[2:]),3):
        hist += histogram(difference(*triple))
        if n in (60,180):
            result[str(n)] = dict(**stats(hist),hist=hist.tolist())
    return result


def fixed(r,browser,cam):
    """只重现 T6.2 的单机位固定段，不算光流或环绕，不写入终验缓存。"""
    r.open(browser)
    plan = [dict(c=pose(r.cams[cam],0),cut=i==-FIXED_WARM,i=i) for i in range(-FIXED_WARM,180)]
    seq,track = sequence(r,plan,f'{cam}-fixed-180')
    r.save()
    if len(seq)!=180 or r.errors: raise RuntimeError(f'固定段缺帧或页面报错 {len(seq)} {r.errors[:3]}')
    write(r.out/'fixed.json',dict(camera=cam,track=track,segments=fixed_histograms(seq)))


def sway_detail(moving, held):
    """同一时刻的运动帧和定格收敛图。只计与参照同向的边缘，减少把噪声当成清晰度的机会。"""
    def gradient(pic):
        a = cv2.GaussianBlur(pic.astype('f'),(5,5),.85)
        return np.stack([cv2.Sobel(a,-1,x,1-x,scale=1/8) for x in (0,1)])
    a,b = gradient(moving),gradient(held)
    energy = float((b*b).sum())
    return dict(edgeRatio=round(float((a*b).sum())/energy,4) if energy else None,
                error=round(float(cv2.absdiff(moving,held).mean()),3))


def spot_map(a):
    """比周围一圈都亮或都暗的幅度，去掉邻域不全的外三圈。"""
    ring = cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(7,7))
    ring[1:6,1:6] &= 1-cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(5,5))
    light = cv2.subtract(a,cv2.dilate(a,ring))
    dark = cv2.subtract(cv2.erode(a,ring),a)
    return cv2.max(light,dark)[3:-3,3:-3]


def sway_spots(frames):
    """在平整的背光面找比周围一圈都亮或都暗的小点。固定点阵不会触发跨帧差分。"""
    if min(frames[0].shape)<7: return None
    hist = np.zeros(511,'i8')
    for a in frames: hist += histogram(spot_map(a))
    return dict(p99=stats(hist)['p99'],max=int(np.flatnonzero(hist)[-1]))


def spot_candidates(frame,reference):
    """按比参照多出的网点强度排出三块互不重叠的区域，仅供选框。"""
    if frame.shape!=reference.shape or min(frame.shape)<7:
        raise ValueError('两幅图应等大，且宽高均不少于 7 像素')
    height,width = frame.shape
    h,w = min(64,height),min(96,width)
    # 限制单个亮点的权重，避免一颗微粒排在整片细密网点前。共用的纹理在求和时抵消。
    delta = np.minimum(spot_map(frame),8).astype('f') - np.minimum(spot_map(reference),8)
    # 只统计裁框内部邻域完整的像素，坐标和 --sway 的 --crop 一致。
    sums = cv2.boxFilter(delta,-1,(w-6,h-6),anchor=(0,0),normalize=False)[:height-h+1,:width-w+1]
    rows = []
    for _ in range(3):
        _,peak,_,(x,y) = cv2.minMaxLoc(sums)
        if peak<=0: break
        rows.append(dict(box=[x,y,w,h],score=round(peak/((w-6)*(h-6)),5)))
        sums[max(0,y-h+1):y+h,max(0,x-w+1):x+w] = 0
    return rows


def scan_spots(current,reference):
    """同机位、同顺序取的两组 PNG。仍需看原图和连续帧确认，不参与抗闪烁判定。"""
    def names(p): return {f.name for f in p.glob('*.png') if f.is_file()}
    def gray(f):
        with Image.open(f) as im: return np.asarray(im.convert('L'))
    files = names(current)
    if not files or files!=names(reference): raise ValueError('两目录需有相同且非空的 PNG 文件列表')
    return {n:spot_candidates(gray(current/n),gray(reference/n)) for n in sorted(files)}


def sway_rim(moving, held, water):
    """用共同原画定位轮廓外平坦的蓝水，只计多出的亮度，避开抗锯齿和触手间的明暗界线。"""
    def disk(r):
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(2*r+1,2*r+1))
    near = disk(3)
    flat = cv2.dilate(held,near)-cv2.erode(held,near) <= 10
    band = flat & (cv2.erode(water,near)>0) & (cv2.erode(water,disk(10))==0)
    if not band.any(): return None
    excess = cv2.subtract(moving,held)[band]
    # 白顶帽滤波只留下比邻域更亮的窄线，平滑的水色渐变不计入。
    ridge = cv2.morphologyEx(moving,cv2.MORPH_TOPHAT,disk(4))[band]
    return dict(pixels=int(excess.size),mean=round(float(excess.mean()),3),
                p99=stats(histogram(excess))['p99'],ridge99=stats(histogram(ridge))['p99'])


def compare_sway(reference, runs):
    """同一张原画定格当作公共参照。避免一版的运动帧和定格都变糊，自己比自己反而得分更高。"""
    def load(path,frame):
        info = json.loads((path/'sway.json').read_text(encoding='utf8'))
        with Image.open(path/f'{frame}.png') as im:
            water = None
            if frame=='held':
                r,g,b = cv2.split(np.asarray(im.convert('RGB')))
                water = ((b>g)&(g>r)).astype('u1')
            return info,np.asarray(im.convert('L')),water
    source,held,water = load(reference,'held')
    result = {}
    for path in runs:
        info,frame,_ = load(path,'moving')
        if held.shape!=frame.shape or any(info[k]!=source[k] for k in ('track','flow','camera','time')):
            raise ValueError(f'机位、尺寸或回放不同，不能比较 {path}')
        rows = []
        for row in source['boxes']:
            x,y,w,h = row['box']
            crop = frame[y:y+h,x:x+w]
            ref = held[y:y+h,x:x+w]
            rim = sway_rim(crop,ref,water[y:y+h,x:x+w])
            rows.append(dict(box=row['box'],spots=sway_spots([crop]),blueRim=rim,**sway_detail(crop,ref)))
        result[str(path)] = rows
    return result


def sway(r,browser,cam,boxes,lead):
    """连续帧最后一张与同一姿态重复绘制六轮的图配对，不停水流、不换相机，也不改变画质。"""
    r.open(browser)
    r.pose(cam)
    if lead: r.ev('n=>__dt.step(n)',lead)
    plan = [dict(c=r.cams[cam],cut=i==-WARM,i=i) for i in range(-WARM,FRAMES)]
    seq,track = sequence(r,plan,'sway')
    state = '()=>[__dt.clock.t,...__dt.camera.matrixWorld.elements,__dt.F.flow.value]'
    pose0 = r.ev(state)
    r.image('moving',r.screen())
    # 和拍照一样，把鱼和饲料上一帧姿态同步到当前时刻，避免定格后仍反复按末帧速度回投。
    r.ev("""async ()=>{const d=__dt;
        d.fish.hold(); d.feed?.update(0,d.clock.t);
        for(let i=0;i<96;i++){
            d.pipe.render(d.clock.t);
            if(i%8===7) await d.renderer.backend.device.queue.onSubmittedWorkDone();
        }
        await d.luma('held');
    }""")
    held = take(r.ev('window.__page')+'/held').reshape(r.h,r.w)
    r.image('held',r.screen())
    r.save()
    if r.ev(state)!=pose0 or r.errors:
        raise RuntimeError(f'定格时机位、时钟、水流改变或页面报错 {r.errors[:3]}')
    rows = []
    for j,(x,y,w,h) in enumerate(boxes):
        clip = [a[y:y+h,x:x+w] for a in seq]
        ref = held[y:y+h,x:x+w]
        detail = sway_detail(clip[-1],ref)
        temporal = stats(sum(histogram(difference(*p)) for p in zip(clip,clip[1:],clip[2:])))
        rows.append(dict(box=[x,y,w,h],**detail,temporal=temporal,spots=sway_spots(clip)))
        r.image(f'sway-{j}',np.vstack([np.hstack(clip[-7:-3]),np.hstack([*clip[-3:],ref])]))
    report = dict(track=track,camera=cam,lead=lead,time=pose0[0],flow=pose0[-1],frames=FRAMES,boxes=rows)
    write(r.out/'sway.json',report)
    print(report,flush=True)


def main():
    ap = parser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--base-port',type=int,help='改前快照的端口')
    mode.add_argument('--motes',metavar='机位',help='只诊断悬浮微粒，不参与快查判定')
    mode.add_argument('--fixed',metavar='机位',help='复现 T6.2 的单个固定机位，输出 60 和 180 帧直方图')
    mode.add_argument('--orbit',metavar='机位',help='转镜时逐帧检查工作网格频率，配合 --crop')
    mode.add_argument('--sway',metavar='机位',help='对比摆动末帧和同姿态定格收敛图，配合 --crop')
    mode.add_argument('--compare-sway',type=Path,nargs='+',metavar='目录',help='离线用第一份定格对照后面各份的运动帧')
    mode.add_argument('--scan-spots',type=Path,nargs=2,metavar=('待查目录','参照目录'),help='离线对照同名 PNG，给出待复查的网点裁框')
    ap.add_argument('--crop',type=int,nargs=4,action='append',metavar=('X','Y','宽','高'),help='摆动或转镜局部，可重复指定')
    ap.add_argument('--lead',type=int,default=0,help='摆动检查预热之前额外推进的帧数')
    ap.add_argument('--spot',type=int,nargs=3,metavar=('X','Y','帧'),help='复查同一个微粒位置（从零计）')
    ap.add_argument('--quality',choices=['full','live'],help='指定微粒、固定段、转镜或摆动检查的渲染模式，默认随设备')
    a = ap.parse_args()
    if a.scan_spots:
        try: print(json.dumps(scan_spots(*a.scan_spots),ensure_ascii=False))
        except (OSError,ValueError) as e: ap.error(str(e))
        return 0
    if a.compare_sway:
        if len(a.compare_sway)<2: ap.error('--compare-sway 需要参照目录和至少一个运动目录')
        print(json.dumps(compare_sway(a.compare_sway[0],a.compare_sway[1:]),ensure_ascii=False))
        return 0
    if a.spot and not a.motes: ap.error('--spot 需配合 --motes')
    if a.quality and a.base_port: ap.error('--quality 需配合 --motes、--fixed、--orbit 或 --sway')
    if a.orbit and a.quality=='full': ap.error('--orbit 需要实时画面的采样网格')
    if a.lead<0 or (a.lead and not a.sway): ap.error('--lead 需配合 --sway，且不能为负')
    if a.sway or a.orbit:
        if not a.crop: ap.error('--sway 和 --orbit 需配合 --crop')
        w,h = map(int,a.size.split('x'))
        minimum = 32 if a.orbit else 5
        for x,y,width,height in a.crop:
            if min(x,y)<0 or min(width,height)<minimum or x+width>w or y+height>h: ap.error(f'--crop 越界或不足 {minimum} 像素')
    elif a.crop: ap.error('--crop 需配合 --sway 或 --orbit')
    if a.spot and not all(0<=v<end for v,end in zip(a.spot,(*map(int,a.size.split('x')),FRAMES))):
        ap.error('--spot 超出画布或帧数范围')
    hold()
    t0 = time.time()
    name = next((k for k in ('motes','sway','fixed','orbit') if getattr(a,k)),'flicker-fast')
    r = Run(a,[name])
    if a.orbit and a.orbit not in r.cams: ap.error(f'未知机位 {a.orbit}')
    with sync_playwright() as p:
        b = Browser(p,r.w,r.h,hold.index)
        if a.orbit:
            orbit(r,b,a.orbit,a.crop)
            b.close()
            return 0
        if a.fixed:
            fixed(r,b,a.fixed)
            b.close()
            return 0
        if a.sway:
            sway(r,b,a.sway,a.crop,a.lead)
            b.close()
            return 0
        if a.motes:
            motes(r,b,a.motes,a.spot)
            b.close()
            return 0
        new = record(r,b)
        a.port = a.base_port
        old = record(r,b)
        b.close()
    segments = judge(new,old,r.out)
    write(r.out/'fast.json',dict(scene=a.scene,segments=segments,passed=all(s['passed'] for s in segments.values()),seconds=round(time.time()-t0,1)))
    return 0


if __name__=='__main__':
    sys.exit(main())
