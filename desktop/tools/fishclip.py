"""鱼的动态片段（鱼类规格 4.2 第 4 项）：python -X utf8 tools/fishclip.py <输出目录> --scene classic --id cardinal [--sec 3] [--fish cardinal:24]
跟拍同一条鱼，录巡航、急转、抢食三段，每段 --sec 秒，1080p 60 帧，H.264。
固定步长模拟；可用 --index 选个体、--start 选起拍帧，避开遮挡。相机在前玻璃外平滑跟随，固定视角，侧身体长约占画面宽的 --fill。
--scout N 单独推演开场后的 N 帧，每 6 帧写出全缸的位置和朝向，便于选个体、起拍时间和避让前景。只供选镜。
--pair-port 改前端口 单独录两版巡游，改前逐帧复用本版的鱼群、口部和相机。要求同一场景、鱼单、尺寸和固定步长。
--turntable 单独看一圈，镜头、转速和摆尾起点固定。用 --index 选花色，--fill 0.58 --sec 5 适合核对两面花纹和鳍根。
--event tap|lure|feed|cruise 在真实缸内各自游动，附逐帧动作记录。--wide 固定主机位，--point X Y Z 复用操作落点。
急转：段首给全缸 0.5 秒的惊吓（同 fishgate 的 F4.2 取样）；抢食：段首往这条鱼头顶撒一撮食（撒食种子 40），记录实际反应。
只量数不录像：--measure 先巡游 5 秒，再往缸中央撒 24 粒观察 15 秒，报身轴仰俯角（度）和逐秒剩余粒数，存 <种>-measure.json。
只用来取证据，不改鱼的行为：惊吓和撒食走的都是正式模拟的接口"""
import argparse
import json
import pathlib
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from playwright.sync_api import sync_playwright
from driver import Browser, ROOT, Run, Sink
from slot import hold

SETUP = """([id,index])=>{ const d=__dt, s=d.fish.schools.find(s=>s.spec.id===id); if(!d.fish.__env){ const u=d.fish.update; d.fish.update=(dt,t,env)=>u.call(d.fish,dt,t,{...env,fear:window.__fear||0}); d.fish.__env=true; }
  let i=0, best=-1e9; const B=s.view.inst; for(let k=0;k<s.spec.count;k++){ const o=k*32, sc=Math.abs(B[o]), z=B[o+2]-Math.abs(B[o+1]-d.dims.WY*0.55)*0.5; if(z>best && sc<d.dims.HX*0.6){ best=z; i=k; } }
  if(index!=null){ if(index<0 || index>=s.spec.count) throw Error(id+' 个体编号越界'); i=index; }
  window.__clip={ id, i, c:null }; return i; }"""
# 每帧：按上一帧鱼的位置平滑移相机，再走一帧模拟与渲染；fear 只在段首的 30 帧给
RUN = """async ([list,tag,o])=>{ const d=__dt, C=window.__clip, s=d.fish.schools.find(s=>s.spec.id===C.id), B=s.view.inst, L=s.spec.L*s.sim.growth[C.i], asp=d.camera.aspect;
  for(const [i,k] of list){ const p=[B[C.i*32],B[C.i*32+1],B[C.i*32+2]]; C.c = C.c ? C.c.map((v,j)=>v+(p[j]-v)*o.follow) : p.slice();
    window.__fear = o.fear && k<30 ? 1 : 0; if(o.feed && k===0) d.feed.drop(p[0], p[2], { n:12, seed:40 });
    if(o.event) C.stimulate(k);
    if(!o.wide){
    // 正看前玻璃，按折射后的视深跟随，鱼游到后排也保持同一放大率（同 optics.warpPoint）
    const dist=2.5, {HD,IOR}=d.dims, cz=HD+dist-(HD-C.c[2])/IOR;
    C.fov ??= 2*Math.atan(L/o.fill/asp/2/dist)*180/Math.PI;
    // 直接摆相机，不走 __dt.look：look 会清掉时域历史（pipe.cut），每帧都成了单次采样，鳍膜和叶片的抖动透明会露成网点
    d.camera.position.set(C.c[0], C.c[1], cz); d.controls.target.set(...C.c); d.camera.lookAt(...C.c); d.pipe.aim.value = dist;
    if(d.camera.fov!==C.fov){ d.camera.fov=C.fov; d.camera.updateProjectionMatrix(); }
    }
    d.frame(1/60); if(o.record && (!o.event || i>=0)) C.track.push(C.sample()); if(i>=0 && !o.dry) await d.frameTo(`${tag}-${i}`); }
  window.__fear=0; if(o.record) return C.track.splice(0); }"""

MEASURE = """async ([id,n,feed])=>{ const d=__dt, s=d.fish.schools.find(s=>s.spec.id===id), B=s.view.inst, last=Array.from(s.sim.biteT), rows=[], left=[]; let bites=0;
  if(feed) d.feed.drop(0,0,{ n:24, seed:40 });
  for(let f=0;f<n;f++){ await d.step(1);
    for(let i=0;i<s.spec.count;i++){ const b=s.sim.biteT[i]; if(b>last[i]+1e-6) bites++; last[i]=b; }
    if(f%60===59) left.push(d.feed.pellets.length); if(f%3) continue;
    rows.push(Array.from({ length:s.spec.count },(_,i)=>{ const o=i*32+4; return Math.asin(Math.max(-1,Math.min(1,2*(B[o]*B[o+1]+B[o+2]*B[o+3]))))*180/Math.PI; })); }
  return { rows, left, bites }; }"""


# 选镜时只推进仿真，保留原缸、起点和鱼单。录制时重新开页，完整渲染预热与跟拍。
SCOUT = """n=>{
  const d=__dt, schools=d.fish.schools, {HX,HD,WY}=d.dims, rows=[], draw=d.pipe.render;
  const fish=schools.flatMap(s=>Array.from({length:s.spec.count},(_,i)=>({
    id:s.spec.id,i,L:s.spec.L*s.sim.growth[i],D:s.spec.deep
  })));
  try {
    d.pipe.render=()=>{};
    for(let t=0;t<=n;t++){
      if(t%6===0) rows.push(schools.flatMap(s=>Array.from({length:s.spec.count},
        (_,i)=>Array.from(s.view.inst.slice(32*i,32*i+8)))));
      if(t<n) d.frame(1/60);
    }
  } finally { d.pipe.render=draw; }
  return {HX,HD,WY,fish,rows};
}"""


def tilt(rows):
    """逐条逐帧的仰俯角统计；together = 同一时刻超过 20° 的个体占比，取全程最大"""
    v = sorted(abs(a) for r in rows for a in r)
    return dict(median=round(v[len(v)//2],1), p95=round(v[int(len(v)*.95)],1), max=round(v[-1],1), together=round(max(sum(abs(a)>20 for a in r)/len(r) for r in rows),2))


def measure(a, out):
    r = Run(SimpleNamespace(out=str(ROOT/'.tmp/check/fishclip'), scene=a.scene, port=a.port, size='960x540', query={'fish':a.fish} if a.fish else {}), ['fishclip'])
    with sync_playwright() as p:
        b = Browser(p, 960, 540, hold.index); r.open(b); r.ev('n=>__dt.step(n)', 120)
        cruise, feed = r.ev(MEASURE, [a.id,300,False]), r.ev(MEASURE, [a.id,900,True]); b.close(not r.errors)
    res = dict(scene=a.scene, id=a.id, cruise=tilt(cruise['rows']), feed=tilt(feed['rows'][:200]), left=feed['left'], bites=feed['bites'], errors=list(dict.fromkeys(r.errors)))
    (out/f'{a.id}-measure.json').write_text(json.dumps(res, ensure_ascii=False, indent=1), 'utf8'); print(json.dumps(res, ensure_ascii=False))


# 先记录真实巡游。两版网格不同时，碰撞可能让下一帧的路线发生变化。
# 只在改前的取证页替换绘制数据，保留每帧的时间、转弯和鳍面动画。
TRACK = """()=>{
  const d=__dt, C=window.__clip;
  C.track=[];
  C.sample=()=>({pos:d.camera.position.toArray(),tgt:d.controls.target.toArray(),fov:d.camera.fov,aim:d.pipe.aim.value,
    time:d.clock.t, fish:Object.fromEntries(d.fish.schools.map(s=>{
      const v=s.view,n=s.spec.count;
      if(v.inst.length/v.cap!==32) throw Error('鱼体实例布局变化');
      return [s.spec.id,{body:Array.from(v.inst.subarray(0,n*32)),jaw:v.jaw && Array.from(v.jaw.subarray(0,n*4))}];
    }))});
}"""

REPLAY = """async ([rows,tag])=>{
  const d=__dt,f=d.fish,C=window.__clip;
  if(!C.restore){
    const step=f.update;
    C.restore=f.update=(...args)=>{
      step.apply(f,args);
      for(const s of f.schools){
        const v=s.view, a=C.pose.fish[s.spec.id];
        if(a?.body.length!==s.spec.count*32 || !!a.jaw!==!!v.jaw) throw Error('鱼单或口部布局变化 '+s.spec.id);
        v.inst.set(a.body); if(v.jaw) v.jaw.set(a.jaw);
      }
      f.touch();
    };
  }
  for(const [i,c] of rows){
    C.pose=c;
    d.camera.position.set(...c.pos); d.controls.target.set(...c.tgt); d.camera.lookAt(...c.tgt);
    d.camera.fov=c.fov; d.camera.updateProjectionMatrix(); d.pipe.aim.value=c.aim;
    d.frame(1/60);
    if(JSON.stringify(C.sample())!==JSON.stringify(c)) throw Error('回放和原始帧不同 '+i);
    if(i>=0) await d.frameTo(tag+'-'+i);
  }
}"""


def paired(r, browser, out, a, i, n):
    """两页轮流按同一小段轨迹出片。只让有限帧驻留在内存中。"""
    from contextlib import ExitStack
    from flicker import take
    import hashlib
    old = Run(SimpleNamespace(**(vars(r.args)|dict(port=a.pair_port))),['fishclip'])
    old.open(browser)
    old.ev('n=>__dt.step(n)',a.start-60)
    old.ev(SETUP,[a.id,i])
    for key in ('gpu','actualSize','seeds'):
        if r.meta[key]!=old.meta[key]: raise ValueError(f'两版 {key} 不一致')
    digest = hashlib.sha256()
    streams = []
    with ExitStack() as stack:
        for page,tag in ((r,'current'),(old,'before')):
            page.ev(TRACK)
            cmd = ['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s',a.size,
                   '-framerate','60','-i','-','-c:v','libx264','-crf','16','-preset','veryfast',
                   '-pix_fmt','yuv420p','-movflags','+faststart',str(out/f'{a.id}-{tag}.mp4')]
            proc = stack.enter_context(subprocess.Popen(cmd,stdin=subprocess.PIPE))
            streams.append((page.ev('window.__page')+'/'+tag,proc))
        for k in range(-60,n,8):
            frames = [(max(-1,j),j) for j in range(k,min(n,k+8))]
            track = r.ev(RUN,[frames,'current',dict(follow=.25,fill=a.fill,record=True)])
            digest.update(json.dumps(track,allow_nan=False).encode())
            old.ev(REPLAY,[[[f[0],p] for f,p in zip(frames,track,strict=True)],'before'])
            for j,_ in frames:
                if j>=0:
                    for prefix,proc in streams: proc.stdin.write(take(f'{prefix}-{j}'))
        for _,proc in streams: proc.stdin.close()
    if any(proc.returncode for _,proc in streams): raise RuntimeError('双片编码失败')
    if r.errors or old.errors: raise RuntimeError((r.errors+old.errors)[0])
    report = dict(scene=a.scene,id=a.id,index=i,start=a.start,frames=n,warm=60,size=a.size,track=digest.hexdigest())
    (out/f'{a.id}-pair.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
    print(report,flush=True)


# 同一落点、同一起拍帧，两版各自游。不得用逐帧覆盖轨迹的 paired() 来验收动作。
EVENT = """o=>{
  const d=__dt, C=window.__clip, s=d.fish.schools.find(s=>s.spec.id===C.id), i=C.i;
  const all=d.fish.schools.flatMap(g=>Array.from({length:g.spec.count},(_,j)=>[g,j,g.spec.L*g.sim.growth[j]]));
  if(o.event==='lure' && !d.lure) throw Error('没有逗鱼光点');
  C.track=[]; C.point=null; C.nibbles=0;
  if(d.lure) d.lure.onNibble=()=>{ C.nibbles++; };
  C.stimulate=k=>{
    const f=k-o.at;
    if(f<0 || o.event==='cruise') return;
    if(!f){
      const p=s.pos[i].clone(), h=s.sim.smv[i], L=s.spec.L*s.sim.growth[i];
      if(o.event==='lure') p.addScaledVector(h,1.45*L).setZ(d.dims.HZ*0.42);
      if(o.event==='tap') p.z=d.dims.HZ;
      if(o.point) p.fromArray(o.point);
      C.point=p.toArray();
      if(o.event==='tap') d.fish.startle(p);
      if(o.event==='feed') d.feed.drop(p.x,p.z,{ n:o.count, seed:o.seed, wafers:o.wafers });
      if(o.event==='lure'){ d.lure.set(true); d.lure.aim(C.point,d.fish.space.field); }
    }
    if(o.event==='tap') window.__fear=Math.max(0,1-(f+1)/144);
    if(o.event==='lure' && k===o.off) d.lure.set(false);
  };
  C.sample=()=>{
    const pellets=d.feed.pellets, v=s.view, face=v.facing(s.sim,i,s.sim.smv[i].clone());
    const nose=v.mouth(s.sim,i,face,s.pos[i].clone()), target=v.attention?.[i]?.target;
    const nearest=pellets.reduce((a,b)=>!a || nose.distanceToSquared(b.p)<nose.distanceToSquared(a.p) ? b : a,null);
    return {
      light:d.lure?.on ? d.lure.p.toArray() : null, nibbles:C.nibbles, left:pellets.length,
      school:all.map(([g,j,L])=>{
        const v=g.view,a=v.attention?.[j],p=g.pos[j],b=v.inst,o=32*j;
        return [p.x,p.y,p.z,g.vel[j].length()/L,g.sim.biteT[j],a?.alarm ?? 0,a?.light ?? 0,b[o+10],b[o+11]];
      }),
      body:Array.from(s.view.inst.subarray(32*i,32*i+16)),jaw:s.view.jaw?.[4*i] ?? 0,
      gaze:s.view.focus ? Array.from(s.view.focus.subarray(4*i,4*i+4)) : null,
      mouth:nose.toArray(), face:face.toArray(), target:target?.toArray() ?? null,
      near:nearest?.p.toArray() ?? null, cool:s.sim.gulpCool[i], still:s.sim.still[i],
      pressure:v.press[i],floor:v.space.ground(nose.x,nose.z),clearance:v.space.field.dist(nose.x,nose.y,nose.z),
      speed:s.vel[i].toArray(),
    };
  };
  return all.map(([g,j,L])=>({id:g.spec.id,i:j,L}));
}"""


def event_clip(r, out, a, index, n):
    from contextlib import ExitStack
    from flicker import take
    name = f'{a.id}-{a.event}'
    options = dict(event=a.event, at=a.at, off=a.off if a.off is not None else n-42,
                   point=a.point, count=a.count, seed=a.seed, wafers=a.wafers, wide=a.wide,
                   follow=.25, fill=a.fill, record=True, dry=a.trace_only)
    fish = r.ev(EVENT, options)
    prefix = r.ev('window.__page')+'/'+name
    rows = []
    with ExitStack() as stack:
        if not a.trace_only:
            cmd = ['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s',a.size,
                   '-framerate','60','-i','-','-c:v','libx264','-crf','16','-preset','veryfast',
                   '-pix_fmt','yuv420p','-movflags','+faststart',str(out/f'{name}.mp4')]
            proc = stack.enter_context(subprocess.Popen(cmd,stdin=subprocess.PIPE))
        batch = 90 if a.trace_only else 10
        for k in range(-60,n,batch):
            frames = [(max(-1,j),j) for j in range(k,min(n,k+batch))]
            rows.extend(r.ev(RUN,[frames,name,options]))
            if r.errors: raise RuntimeError(r.errors[0])
            if not a.trace_only:
                for j,_ in frames:
                    if j>=0: proc.stdin.write(take(f'{prefix}-{j}'))
        if not a.trace_only: proc.stdin.close()
    if not a.trace_only and proc.returncode: raise RuntimeError(f'{name} 编码失败')
    if len(rows)!=n: raise RuntimeError(f'期望 {n} 帧，实得 {len(rows)} 帧')
    report = dict(scene=a.scene,id=a.id,index=index,start=a.start,frames=n,fps=60,size=a.size,quality=a.quality,
                  options=options,point=r.ev('()=>__clip.point'),fish=fish,rows=rows)
    target = out/f'{name}.json'
    target.write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(',',':')),'utf8')
    print(target,report['point'],f"轻啄 {rows[-1]['nibbles']} 次，剩 {rows[-1]['left']} 粒",flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out'); ap.add_argument('--scene', default='classic'); ap.add_argument('--id', default='cardinal'); ap.add_argument('--fish', default='')
    ap.add_argument('--sec', type=float, default=3); ap.add_argument('--fill', type=float, default=0.3); ap.add_argument('--port', type=int, default=5195)
    ap.add_argument('--breath',nargs='?',const='mouth',choices=['mouth','front','belly'],help='单独拍定姿呼吸微距，默认侧面，躯干固定，口鳃按正式时间推进')
    ap.add_argument('--turntable',action='store_true',help='同一尾鱼连续转一圈，依次看两侧、迎面和尾后')
    ap.add_argument('--index', type=int, help='同种鱼的个体编号，从 0 开始')
    ap.add_argument('--start', type=int, default=180, help='开场后经过多少帧开始录制，含 60 帧跟拍预热')
    ap.add_argument('--measure', action='store_true', help='只量身轴仰俯角和吃食效率，不录像')
    ap.add_argument('--scout',type=int,metavar='N',help='推演 N 帧选镜，写出每 6 帧的鱼位、大小和四元数')
    ap.add_argument('--pair-port',type=int,help='改前版本的端口，逐帧配对录制两版真实巡游')
    ap.add_argument('--event',choices=['cruise','tap','lure','feed'],help='单独录一次巡游、敲缸、逗鱼或投喂，附逐帧记录')
    ap.add_argument('--at',type=int,default=30,help='在片段的指定帧触发操作，从 0 开始')
    ap.add_argument('--off',type=int,help='在片段的指定帧关闭光点，默认结束前 42 帧')
    ap.add_argument('--point',nargs=3,type=float,metavar=('X','Y','Z'),help='固定操作落点，投喂只用水平坐标')
    ap.add_argument('--wide',action='store_true',help='保留整缸主机位')
    ap.add_argument('--trace-only',action='store_true',help='只为选择动作片段推演，不编码、不作为成片验收')
    ap.add_argument('--seed',type=int,default=40,help='操作投喂的随机种子')
    ap.add_argument('--count',type=int,default=12,help='普通饵粒数')
    ap.add_argument('--wafers',type=int,default=0,help='沉底片数')
    ap.add_argument('--quality',choices=['full','live'],default='full')
    ap.add_argument('--size',default='1920x1080',help='画幅，宽须为 64 的倍数，高须为偶数')
    a = ap.parse_args()
    w,h = map(int,a.size.split('x'))
    if w<=0 or h<=0 or w%64 or h%2: ap.error('宽需为 64 的倍数，高需为偶数')
    if a.event:
        if a.scout or a.turntable or a.breath or a.measure or a.pair_port:
            ap.error('--event 需要独立记录两版的实际行为，不能套用其他片段的姿态')
        if not 0<=a.at<int(a.sec*60) or not 0<a.fill<=1: ap.error('操作帧必须在片内，0 < --fill ≤ 1')
        if a.event=='lure' and not a.at<(a.off if a.off is not None else int(a.sec*60)-42)<int(a.sec*60):
            ap.error('关闭光点的帧要晚于触发帧且在片内')
        if a.count<0 or a.wafers<0 or a.count+a.wafers>72: ap.error('普通饵和沉底片的总数须在 0–72 之间')
    elif a.trace_only or a.wide or a.point or a.off is not None: ap.error('操作选项需要 --event')
    if a.scout is not None and (a.scout<6 or a.turntable or a.breath or a.measure or a.pair_port):
        ap.error('--scout 单独推演全缸，至少 6 帧')
    if a.pair_port and (a.turntable or a.breath or a.measure or a.sec<1/60 or not 0<a.fill<=1):
        ap.error('--pair-port 单独录巡游，需 0 < --fill ≤ 1，时长至少一帧')
    if a.start<60: ap.error('--start 至少为 60 帧')
    if a.turntable and (a.breath or a.measure): ap.error('转身取景需单独使用，不能和 --breath 或 --measure 合用')
    if a.turntable and (not 0<a.fill<=1 or a.sec<1/60): ap.error('转身取景需 0 < --fill ≤ 1，时长至少一帧')
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True); hold()
    if a.measure: return measure(a, out)
    n = int(a.sec*60)
    r = Run(SimpleNamespace(out=str(ROOT/'.tmp/check/fishclip'), scene=a.scene, port=a.port, size=f'{w}x{h}', quality=a.quality,
                            query=({'fish':a.fish} if a.fish else {}) | ({'glow':1} if a.event=='lure' else {})), ['fishclip'])
    with sync_playwright() as p:
        b = Browser(p, w, h, hold.index); r.open(b)
        if a.scout:
            try:
                trace = r.ev(SCOUT, a.scout)
                if r.errors: raise RuntimeError(r.errors[0])
                target = out/f'{a.scene}-paths.json'
                target.write_text(json.dumps(trace,allow_nan=False,separators=(',',':')), 'utf8')
                print(target, flush=True)
            finally: b.close(not r.errors)
            return
        if a.trace_only: r.ev('()=>{ __dt.pipe.render=()=>{}; }')
        r.ev('n=>__dt.step(n)', a.start-60); i = r.ev(SETUP, [a.id,a.index]); page = r.ev('window.__page')
        if a.event:
            try: event_clip(r,out,a,i,n)
            finally: b.close(not r.errors)
            return
        if a.pair_port:
            try: paired(r,b,out,a,i,n)
            finally: b.close(not r.errors)
            return
        clips = [('cruise', {}, 60), ('turn', {'fear':1}, 0), ('feed', {'feed':1}, 0)]
        if a.breath:
            r.ev("([view,id,i])=>__dt.fishShot(view,id,{i,amp:0})",[a.breath,a.id,i])
            clips = [('breath' if a.breath=='mouth' else 'breath-'+a.breath, {}, 60)]
        if a.turntable:
            # 只设置一次镜头。后续直接改 pin 对象，保留前一帧位置与时域历史，避免逐帧切镜掩盖闪烁。
            r.ev("""([id,i,fill])=>{
              const s=__dt.fish.schools.find(s=>s.spec.id===id);
              __clip.pin=__dt.fishShot('side',id,{i,fill,go:[0,0,0],beat:s.view.gait?.swim.freq ?? 1.5,
                amp:.28,open:.18,flapAmp:.45,dorsal:.86}).pin;
            }""",[a.id,i,a.fill])
            clips = [('turntable', {}, 60)]
        for name, o, lead in clips:
            f = out/f'{a.id}-{name}.mp4'
            ff = subprocess.Popen(['ffmpeg','-y','-loglevel','error','-f','rawvideo','-pix_fmt','rgba','-s',f'{w}x{h}','-framerate','60','-i','-',
                                   '-c:v','libx264','-crf','20','-preset','medium','-pix_fmt','yuv420p','-movflags','+faststart',str(f)], stdin=subprocess.PIPE)
            room = threading.Semaphore(40); tag = f'c{name}'

            def pump():
                for k in range(n):
                    while f'{page}/{tag}-{k}' not in Sink.box: time.sleep(.003)
                    ff.stdin.write(Sink.box.pop(f'{page}/{tag}-{k}')); room.release()
                ff.stdin.close()
            t = threading.Thread(target=pump); t.start()
            frames = [(k-lead if k>=lead else -1, k-lead) for k in range(n+lead)]          # 巡航段先空跑 1 秒让相机跟稳；急转与抢食紧接上一段，相机不断
            for k in range(0, len(frames), 20):
                for fi, _ in frames[k:k+20]:
                    if fi>=0: room.acquire()
                if a.turntable:
                    r.ev("""async ([list,tag,n])=>{ for(const [i,k] of list){
                      const p=__clip.pin;
                      p.yaw=2*Math.PI*Math.max(0,k)/n;
                      p.flap=(k+60)/48;
                      __dt.frame(1/60); if(i>=0) await __dt.frameTo(tag+'-'+i);
                    } }""", [frames[k:k+20],tag,n])
                elif a.breath:
                    r.ev("""async ([list,tag])=>{ for(const [i] of list){
                      __dt.frame(1/60); if(i>=0) await __dt.frameTo(tag+'-'+i);
                    } }""", [frames[k:k+20], tag])
                else:
                    r.ev(RUN, [frames[k:k+20], tag, {'follow':0.25, 'fill':a.fill, **o}])
            t.join()
            if ff.wait()!=0: raise RuntimeError(f'{f} 编码失败')
            print(f, '完成', flush=True)
        b.close(not r.errors)
    print('跟拍第', i, '条')
    if log := dict.fromkeys(r.errors):
        print('\n'.join(log)[:3000])
        if a.turntable: return 1                  # 纹理上传失败也可能录满帧数，此时不能用作前后对照


if __name__=='__main__':
    sys.exit(main())
