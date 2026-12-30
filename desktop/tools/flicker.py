"""T6.2：固定 60 / 180 段，独立 30°/60 与 30°/180 环绕段。桌面版改前对改后，两边画同一批鱼体姿态。
通过条件：大跳变的像素低于 1%，且 P99 扣除画面反差的增幅后不高于改前。
固定段量原始二阶差分。环绕段另做运动补偿：对改前改后用同一种稠密光流（OpenCV DIS，只看画面，不用本项目的速度缓冲）
把前两帧对齐到当前帧再求二阶差分；前后向光流不一致的区域单列。补偿残差仍会混入遮挡和配准误差。
环绕段的原始值照旧记录在 raw，不参与判定。
终验逐组三帧分析。固定段只看原始差分，不算光流。局部峰值、无效区和共同有效区不替代原判定。"""
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import zlib
import numpy as np
from PIL import Image
from driver import write, ROOT, TOOLS, Run, Sink
try:
    import cv2
except ImportError:
    sys.path.append(str(ROOT/'.tmp/stones/lib'))
    import cv2

CAMERAS = ('cam_hero','cam_wood_root','cam_oblique_45')
WARM = 60
BATCH = 20
STRIDE = int(os.environ.get('AQ_FLOW_STRIDE',1))
if STRIDE < 1: raise ValueError('AQ_FLOW_STRIDE 必须为正整数')
TILE = 64
INVALID = 511        # 实际二阶差分只有 0–510


def pose(c, angle):
    t = np.array(c['tgt'])
    x,y,z = np.array(c['pos'])-t
    a = np.deg2rad(angle)
    return dict(c, pos=(t+[x*np.cos(a)+z*np.sin(a),y,z*np.cos(a)-x*np.sin(a)]).tolist())


def stats(hist):
    if not hist.sum(): raise ValueError('没有可统计的有效像素')
    c = hist.cumsum()/hist.sum()
    i = int(np.searchsorted(hist.cumsum(),hist.sum()*.99))
    below = c[i-1] if i else 0
    # p99 是整数灰度级；level 在这一级内按占比细分，乘反差增幅时才不会被取整左右
    return dict(p99=i,level=max(0.,float(i-.5+(.99-below)/(c[i]-below))),
                jump=float(hist[41:].sum()/hist.sum()), pixels=int(hist.sum()))


_own = threading.local()                                 # 光流对象带内部缓存，不能两条线程共用；坐标网格也各用各的


def warp(img, flow, size):
    """按光流取样。UMat 走 OpenCL，在显卡上算；没有 OpenCL 时 OpenCV 自动退回 CPU"""
    w,h = size
    if getattr(_own,'size',None)!=size:
        _own.size, _own.grid = size, cv2.UMat(np.stack(np.meshgrid(np.arange(w,dtype='f4'),np.arange(h,dtype='f4')),-1))
    return cv2.remap(img,cv2.add(flow,_own.grid),None,cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)


def compensated(a, b, c):
    """a、b、c 为相邻三帧。返回对齐到 c 的二阶差分与有效像素。"""
    size = c.shape[::-1]
    frames = (a,b,c)
    a,b,c = (cv2.UMat(v.astype('u1',copy=False)) for v in frames)
    if not hasattr(_own,'dis'):
        _own.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    cb, bc, ca, ac = (_own.dis.calc(*v,None) for v in ((c,b),(b,c),(c,a),(a,c)))
    good = np.ones(size[::-1],bool)
    for f,g in ((cb,bc),(ca,ac)):
        good &= cv2.magnitude(*cv2.split(cv2.add(f,warp(g,f,size)))).get()<1.0
    fa,fb,fc = (cv2.UMat(v.astype('f4')) for v in frames)
    return np.abs(cv2.addWeighted(cv2.add(warp(fa,ca,size),fc),1,warp(fb,cb,size),-2,0).get()), good


def judge(new, old, gain=1):
    """gain 是画面反差比改前大的倍数：同样的水纹、草叶，反差大一半，逐帧差值也大一半。
    整数级没涨就算过；涨了要看细分读数，涨幅不能超过反差的涨幅"""
    fine = lambda s:s.get('level',s['p99'])
    return new['jump'] < .01 and (new['p99']<=old['p99'] or fine(new)<=fine(old)*gain)


def check():
    h = np.zeros(511,int)
    h[[0,7,41]] = [9800,101,99]
    z = stats(h)
    rng = np.random.default_rng(3)
    t = cv2.GaussianBlur(rng.normal(128,90,(300,460)).astype('f4'),(0,0),1.6).clip(0,255)
    pan = [t[20:270,20+6*i:400+6*i] for i in range(3)]
    jump = lambda seq: float((lambda d,g:(d[g]>40).mean())(*compensated(*seq)))
    spark = [v.copy() for v in pan]
    spark[1][rng.random(spark[1].shape)<.05] = 255
    return {'相等且纯平移':judge(z,z) and jump(pan)<.01,'平移加闪点':jump(spark)<.01,
            '基线超出':judge(z,dict(z,p99=6,level=5.8)),
            '跳变等于1%':judge(dict(z,jump=.01),z),
            '涨得比反差多':judge(dict(z,p99=9,level=9.),z,1.2)}


def take(name):
    """等某一帧的灰度图到齐（页面边画边传，可能比这里先到或后到）"""
    for _ in range(6000):
        if name in Sink.box:
            return np.frombuffer(Sink.box.pop(name),'u1')
        time.sleep(.005)
    raise TimeoutError(f'等不到画面 {name}')


def difference(a,b,c):
    """0–510，用 16 位避免溢出。"""
    return cv2.absdiff(cv2.add(a,c,dtype=cv2.CV_16U),cv2.add(b,b,dtype=cv2.CV_16U))


def histogram(d):
    return cv2.calcHist([d],[0],None,[511],[0,511]).ravel().astype('i8')


def raw_diff(a,b,c):
    return histogram(difference(a,b,c))


def tiles(jump):
    """各屏幕块的跳变占比，边缘按实际面积。"""
    h,w = jump.shape
    y,x = np.arange(0,h,TILE),np.arange(0,w,TILE)
    counts = np.add.reduceat(np.add.reduceat(jump,y,axis=0,dtype='i4'),x,axis=1)
    return counts / np.outer(np.minimum(h-y,TILE),np.minimum(w-x,TILE))


def local_peak(rates):
    """全段最强和持续最久的局部跳变。复用全局 1% 作定位提示，不作为新门槛。"""
    peak = longest = None
    streak = np.zeros_like(rates[0],dtype=int)
    for i,rate in enumerate(rates,2):
        streak = (streak+1)*(rate>=.01)
        if peak is None or rate.max()>peak['jump']:
            y,x = np.unravel_index(rate.argmax(),rate.shape)
            peak = dict(frame=i,x=x*TILE,y=y*TILE,jump=rate[y,x])
        if longest is None or streak.max()>longest['triples']:
            y,x = np.unravel_index(streak.argmax(),rate.shape)
            longest = dict(end=i,x=x*TILE,y=y*TILE,triples=streak[y,x])
    return dict(tileSize=TILE,peak=peak,longest=longest)


def measure_frame(i,a,b,c,flow=True):
    raw = difference(a,b,c)
    jump = raw>40
    row = dict(hist=histogram(raw),tiles=tiles(jump))
    if flow and (i-2)%STRIDE==0:
        d,good = compensated(a,b,c)
        v = np.minimum(d,510).astype('u2')
        v[~good] = INVALID
        # 保留逐像素残差才能在两版同一位置取交集。每帧独立压缩，限制缓存及内存开销。
        row.update(flow=np.frombuffer(zlib.compress(v,1),'u1'), excluded=int(np.count_nonzero(jump & ~good)))
    return row


def flow_pair(rows):
    """两侧各自的补偿直方图、共同有效区直方图，以及无效区中原始跳变的数量。"""
    a,b = [np.frombuffer(zlib.decompress(r['flow']),'u2') for r in rows]
    common = (a!=INVALID)&(b!=INVALID)
    result = []
    for v,r in zip((a,b),rows):
        h = histogram(v)
        result.append((h,histogram(v[common]) if common.any() else np.zeros_like(h),
                       dict(valid=int(h.sum()),excludedJumps=int(r['excluded']))))
    return result


def flow_summary(records,raw):
    hist,common,series = zip(*records)
    samples = len(series)*int(raw[0].sum())
    invalid = samples-sum(s['valid'] for s in series)
    lost = sum(s['excludedJumps'] for s in series)
    jumps = sum(int(h[41:].sum()) for h in raw)
    shared = sum(common)
    return dict(triples=len(series),coverage=1-invalid/samples,invalidPixels=invalid,invalidJumps=lost,
                invalidJumpRate=lost/invalid if invalid else None,shareOfJumpsExcluded=lost/jumps if jumps else None,
                compensated=stats(sum(hist)),commonCoverage=float(shared.sum()/samples),
                common=stats(shared) if shared.sum() else None)


NEW = """async ([frames,tag])=>{
  const d=__dt,out=[],up=[];
  for(const {c,cut,i,locked} of frames){
    if(cut) d.pipe.cut();
    d.camera.position.set(...c.pos);d.controls.target.set(...c.tgt);d.camera.lookAt(...c.tgt);
    d.camera.fov=c.fov;d.camera.updateProjectionMatrix();
    if(locked) d.fish.locked=locked;
    d.frame(1/60);
    if(i>=0) up.push(d.luma(`${tag}-${i}`));
    if(up.length>5) await up.shift();
    out.push([c,Object.fromEntries(d.fish.schools.map(s=>{
      const v=s.view,stride=v.inst.length/v.cap;
      if(stride!==32) throw Error('鱼体实例布局变化');
      return [s.spec.id,s.pos.map((_,i)=>Array.from(v.inst.subarray(i*stride,(i+1)*stride)))];
    })),d.clock.t,i]);
  }
  await Promise.all(up);await d.renderer.backend.device.queue.onSubmittedWorkDone();
  return out;
}"""


LOCK = """()=>{
  const f=__dt.fish, update=f.update;
  f.update=(...args)=>{
    update.apply(f,args);
    // 让原仿真照常推进，只在绘制前替换包含上一帧的实例槽。
    for(const s of f.schools){
      const rows=f.locked[s.spec.id];
      if(rows?.length!==s.pos.length || rows.some(a=>a.length!==32)) throw Error('回放鱼种或数量不符 '+s.spec.id);
      rows.forEach((a,i)=>s.view.inst.set(a,i*32));
    }
    f.touch();
  };
}"""


def save_track(folder,cam,record):
    data = json.dumps(record,allow_nan=False).encode()
    (folder/f'{cam}.json.gz').write_bytes(gzip.compress(data,compresslevel=1))
    return hashlib.sha256(data).hexdigest()


def read_track(folder,cam,digest):
    data = gzip.decompress((folder/f'{cam}.json.gz').read_bytes())
    if hashlib.sha256(data).hexdigest()!=digest: raise ValueError(f'{cam} 回放摘要不符')
    return json.loads(data)


def same_inputs(a,b):
    for x,y,keys in [(a,b,('scene','seeds','actualSize','gpu','browser')),
                     (a['temporal'],b['temporal'],('assets','step','warmup','flowStride','opencv'))]:
        for key in keys:
            if x[key]!=y[key]: raise ValueError(f'{key} 不同，不能判定同内容回归')


def cache_rows(saved, rows, info):
    arrays = {'info':json.dumps(info)}
    for tag,seq in rows.items():
        for i,row in seq.items():
            for k,v in row.items():
                arrays[f'{tag}/{i}/{k}'] = v
    tmp = saved.with_suffix(f'.{os.getpid()}.npz')
    np.savez(tmp,**arrays)
    os.replace(tmp,saved)


def load_rows(saved,key):
    rows = {}
    with np.load(saved) as z:
        info = json.loads(str(z['info']))
        if info['key']!=key: return None
        for key in z.files:
            if key=='info': continue
            tag,i,k = key.split('/')
            rows.setdefault(tag,{}).setdefault(int(i),{})[k] = z[key]
    return rows,info


def conclude(out,tag,n,sides,end,paired,scale=1):
    indices = range(2,n)
    pairs = {i:paired[i].result() for i in indices if i in paired}
    series,raw,diag = [],[],[]
    for side,seq in enumerate(sides):
        raw.append(sum(seq[i]['hist'] for i in indices))
        series.append([dict(frame=i,**stats(seq[i]['hist']),**(pairs[i][side][2] if i in pairs else {})) for i in indices])
        diag.append(dict(local=local_peak([seq[i]['tiles'] for i in indices]),
                         **(flow_summary([p[side] for p in pairs.values()],[seq[i]['hist'] for i in pairs]) if pairs else dict(triples=len(indices)))))
    new,ref = map(stats,raw)
    result = dict(current=new,baseline=ref,gain=scale,passed=judge(new,ref,scale))
    if '-orbit-' in tag:
        new,ref = [d['compensated'] for d in diag]
        result = dict(current=new,baseline=ref,gain=scale,passed=judge(new,ref,scale),raw=result)
    name = tag.rsplit('-',1)[0]+f'-{n}'
    write(out/(name+'.json'),dict(current=series[0],baseline=series[1],hist=[h.tolist() for h in raw],timeEnd=end))
    result['diagnostics'] = dict(current=diag[0],baseline=diag[1])
    if all(d.get('common') for d in diag):
        result['diagnostics']['commonPassed'] = judge(diag[0]['common'],diag[1]['common'],scale)
    print(name,'过' if result['passed'] else '未过',new,ref,f'反差 ×{scale:.2f}',flush=True)
    return name,result


def asset_digest():
    """跨桌面构建对拍时核对素材内容，文件名和顺序一并计入。"""
    root = TOOLS.parent/'public/assets'
    h = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_file():
            h.update(path.relative_to(root).as_posix().encode()+b'\0'+hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def detail(total, n):
    """整段平均后的明暗细节强弱：相邻像素差的 P90。先平均再取差，逐帧乱闪会互相抵消，抬不高这个数。"""
    a = total/n
    d = np.concatenate([np.abs(np.diff(a,axis=k)).ravel() for k in (0,1)])
    return float(np.partition(d,int(d.size*.9))[int(d.size*.9)])


def gain(new, old):
    """画面反差比改前大多少倍。反差变小时按 1 算，不因为画面变平就收紧。"""
    return max(1.,new/max(old,.25))


def roster(r):
    return dict(r.ev('__dt.fish.schools.map(s=>[s.spec.id,s.pos.length])'))


def base_page(r, browser):
    """改前的桌面版，由 check.py 从提交里构建并起好服务。画质、尺寸和种子与改后相同。"""
    old = Run(SimpleNamespace(**{**vars(r.args),'port':r.args.base_port,'out':str(r.out/'base')}),['T6.2'])
    old.quality = r.quality
    old.open(browser)
    return old


def run(r, browser):
    if not getattr(r.args,'base_port',None): raise ValueError('T6.2 比的是改前和改后，要有改前快照的端口。请用 python tools/check.py flicker [--base 提交]')
    store = ROOT/'.tmp/check/flicker-base'
    store.mkdir(parents=True,exist_ok=True)
    summary = {}
    temporal = r.meta['temporal'] = dict(step=1/60,warmup=WARM,start=20+1/60,fish='改前页面锁定改后的逐帧鱼体',
                                        flowStride=STRIDE,base={},trajectory={},opencv=cv2.__version__)
    segments = [('fixed',180,[60,180]),('orbit',60,[60]),('orbit',180,[180])]

    def measure(src,tag,batches,render,side):
        # 按批回读，渲染下一批时并行算光流。每个机位结束就释放画面和压缩残差。
        jobs,record,seq,total = {},[],[],0
        length = int(tag.rsplit('-',1)[1])
        for batch in batches:
            data = render(batch,tag)
            record.append(data)
            for *_,i in data:
                if i<0: continue
                img = take(f'{src}/{tag}-{i}').reshape(r.h,r.w)
                if '-fixed-' in tag: total = total+img.astype('f4')
                if i in (0,length-1):
                    Image.fromarray(img).save(r.out/f'{tag}-{i}-{side}.png',compress_level=1)
                seq.append(img)
                if i>=2:
                    jobs[i] = pool.submit(measure_frame,i,*seq,'-orbit-' in tag)
                    seq.pop(0)
        return jobs,record,detail(total,length) if '-fixed-' in tag else None

    temporal['assets'] = asset_digest()
    replay = getattr(r.args,'replay',None)
    if replay:
        source = json.loads((Path(replay)/'metadata.json').read_text(encoding='utf8'))
        same_inputs(source,r.meta)
        if source['errors'] or set(source['temporal']['trajectory'])!=set(CAMERAS): raise ValueError('回放来源有错误或缺机位')
        temporal['replay'] = replay
    code = temporal['assets']+f"{getattr(r.args,'base_id','')} {STRIDE} {WARM} {cv2.__version__}"+hashlib.sha256((TOOLS/'flicker.py').read_bytes()).hexdigest()
    lacks = set()
    with ThreadPoolExecutor(2) as pool, ThreadPoolExecutor(2) as pairing:
        for n,cam in enumerate(CAMERAS):
            if n: r.open(browser)
            page,record,new,fine = r.ev('window.__page'),{},{},{}
            fish = roster(r)
            if replay:
                expected = source['temporal']['trajectory'][cam]
                locked = read_track(Path(replay),cam,expected)
                r.ev(LOCK)

            def plan(tag,kind,length,states=None):
                angles = np.linspace(-15,15,length) if kind=='orbit' else np.zeros(length)
                frames = [dict(c=pose(r.cams[cam],angles[max(i,0)]),cut=i==-WARM,i=i) for i in range(-WARM,length)]
                if states:
                    for frame,item in zip(frames,[item for batch in states[tag] for item in batch],strict=True): frame['locked'] = item[1]
                return [frames[k:k+BATCH] for k in range(0,len(frames),BATCH)]
            for kind,length,_ in segments:
                tag = f'{cam}-{kind}-{length}'
                new[tag],record[tag],fine[tag] = measure(page,tag,plan(tag,kind,length,locked if replay else None),lambda batch,t:r.ev(NEW,[batch,t]),0)
            track = temporal['trajectory'][cam] = save_track(r.out,cam,record)
            if replay and track!=expected: raise ValueError(f'{cam} 回放后的机位、时间或轨迹不符')
            # 逐像素数据较大，每缸每个机位只保留一份终验和一份抽样，先核验键再读。
            key = hashlib.sha256((code+f'{r.args.scene} {r.w}x{r.h}'+track+browser.version).encode()).hexdigest()
            saved = store/f"{r.args.scene}-{cam}-{'full' if STRIDE==1 else 'sample'}.npz"
            cached = load_rows(saved,key) if saved.exists() else None
            reuse = cached is not None
            if reuse:
                ref,info = cached
                del cached
            else:
                old = base_page(r,browser)
                was,ref = roster(old),{}
                differ = sorted(s for s in was.keys()|fish.keys() if was.get(s)!=fish.get(s))
                if not differ: old.ev(LOCK)          # 鱼种和数量一样，两边画同一批姿态；不一样就各游各的，只比全屏统计
                info = dict(key=key,lacks=differ,detail=None)
                for kind,length,_ in segments:
                    tag = f'{cam}-{kind}-{length}'
                    ref[tag],seen,d = measure(old.ev('window.__page'),tag,plan(tag,kind,length,None if differ else record),lambda batch,t:old.ev(NEW,[batch,t]),1)
                    info['detail'] = d if d is not None else info['detail']
                    if any(abs(a[2]-b[2])>1e-6 for x,y in zip(record[tag],seen,strict=True) for a,b in zip(x,y,strict=True)): raise ValueError(f'{tag} 改前改后的时钟对不上')
                old.pg.close()
                r.errors += [f'改前页面：{e}' for e in old.errors]
            lacks |= set(info['lacks'])
            scale = gain(fine[f'{cam}-fixed-180'],info['detail'])
            temporal['base'][cam] = dict(reused=reuse,**info,current=fine[f'{cam}-fixed-180'],gain=scale)
            for kind,length,names in segments:
                tag = f'{cam}-{kind}-{length}'
                # 固定段前 58 组同时用于 60 和 180 帧，解压配对一次，两段按原顺序汇总。
                paired = {}
                for i in range(2,length):
                    for side in ([new] if reuse else [new,ref]):
                        side[tag][i] = side[tag][i].result()
                    if 'flow' in new[tag][i]:
                        paired[i] = pairing.submit(flow_pair,[new[tag][i],ref[tag][i]])
                for size in names:
                    batch,last = divmod(WARM+size-1,BATCH)
                    name,result = conclude(r.out,tag,size,[new[tag],ref[tag]],record[tag][batch][last][2],paired,scale)
                    summary[name] = result
                del new[tag]
            if not reuse and not r.errors: cache_rows(saved,ref,info)
            del ref
            r.save()
    return dict(segments=summary,lacks=sorted(lacks),standins={},passed=all(v['passed'] for v in summary.values()))
