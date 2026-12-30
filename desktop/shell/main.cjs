/* 桌面壳：本地文件经自定义协议提供（资产要用 fetch，file:// 不行），只开一个窗口，不给页面任何 Node 能力 */
const { app, BrowserWindow, protocol, net, screen } = require('electron');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const state = require('./state.cjs');

const DIST = path.join(__dirname, '..', 'dist'), TEST = process.argv.includes('--selftest'), QUERY = process.argv.find(a=>a.startsWith('--query='))?.slice(8);
app.commandLine.appendSwitch('enable-unsafe-webgpu');
app.commandLine.appendSwitch('force_high_performance_gpu');
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');   // 上次开着环境声的，打开就有声
protocol.registerSchemesAsPrivileged([{ scheme:'app', privileges:{ standard:true, secure:true, supportFetchAPI:true, stream:true } }]);

function local(url){
  const u = new URL(url);
  return u.protocol==='app:' && u.host==='tank' && !u.username && !u.password;
}

// 再点一次图标只把开着的那个窗口叫到前面，两口缸同时渲染会抢显卡
let win = /** @type {any} */ (null);
const alone = TEST || app.requestSingleInstanceLock();
if(!alone) app.quit();
app.on('second-instance', () => { if(!win) return; if(win.isMinimized()) win.restore(); win.focus(); });

if(alone) app.whenReady().then(() => {
  protocol.handle('app', async req => {
    if(!local(req.url)) return new Response('forbidden', { status:403 });
    // 两种金鱼的可选动作文件，固定文件名，不开放素材目录。仓库不带这两份文件。
    const motion = new URL(req.url).pathname;
    if(motion==='/.assets-src/ryukin-motion.bin' || motion==='/.assets-src/ranchu-motion.bin'){
      const file = path.join(__dirname, '..', '.assets-src', path.basename(motion));
      try { return new Response(await require('node:fs/promises').readFile(file), { headers:{ 'Content-Type':'application/octet-stream' } }); }
      catch(e){ if(e.code==='ENOENT') return new Response(null, { status:204 }); throw e; }
    }
    const rel = decodeURIComponent(new URL(req.url).pathname), file = path.normalize(path.join(DIST, rel==='/' ? 'index.html' : rel));
    if(file!==DIST && !file.startsWith(DIST+path.sep)) return new Response('forbidden', { status:403 });   // 不许越出产物目录
    const response = await net.fetch(pathToFileURL(file).toString());
    const headers = new Headers(response.headers);
    // 仅本地减面线程需要实例化随包提供的 meshoptimizer；页面和其余线程保持原策略。
    const wasm = /^\/assets\/lod\.worker-[\w-]+\.js$/.test(rel) ? " 'wasm-unsafe-eval'" : '';
    headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self'"+wasm+"; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; worker-src 'self' blob:; connect-src 'self' blob: data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'");
    return new Response(response.body, { status:response.status, headers });
  });
  // 自检和带参数启动是调试用的，不读也不改上次的状态
  const file = path.join(app.getPath('userData'), 'window.json'), keep = !TEST && QUERY===undefined;
  const last = state.clean(keep ? state.read(file) : null, screen.getAllDisplays().map(d=>d.workArea));
  const fullTest = TEST && process.argv.includes('--full-window-test');
  // macOS 自检不另开桌面空间，避免切换动画和窗口启动互相打断。
  const simple = fullTest && process.platform==='darwin';
  if(fullTest && !simple) last.full = true;
  win = new BrowserWindow({ width:1600, height:900, ...last.bounds, fullscreen:last.full, icon:path.join(__dirname, app.isPackaged ? 'icon.png' : 'icon-512.png'), backgroundColor:'#0b0d0f', autoHideMenuBar:true, show:false,
    webPreferences:{ contextIsolation:true, nodeIntegration:false, sandbox:true, backgroundThrottling:false } });
  win.once('ready-to-show', () => {
    if(last.max && !last.full) win.maximize();
    win.show();
    if(simple) win.setSimpleFullScreen(true);
  });
  // 最小化后停下渲染，还原时接着游（主循环把间隔截在 0.05 秒以内，不会跳）
  win.on('minimize', () => win.webContents.setBackgroundThrottling(true)); win.on('restore', () => win.webContents.setBackgroundThrottling(false));
  if(keep){
    let scene = last.scene;
    const save = () => state.write(file, { scene, full:win.isFullScreen(), max:win.isMaximized(), bounds:win.getNormalBounds() });
    win.webContents.on('did-navigate', (e, url) => { scene = state.sceneOf(url) ?? scene; save(); });
    // 一变就记，不等关窗口：关机、断电时等不到关闭事件
    for(const event of ['enter-full-screen','leave-full-screen','maximize','unmaximize','resized','moved','close']) win.on(event, save);
  }
  // 拍照：页面只管给出图片，存到“图片\水族箱”。同名的在后面加序号，不覆盖
  win.webContents.session.on('will-download', (e, item) => {
    if(!item.getURL().startsWith('blob:app://tank/') || item.getMimeType()!=='image/png'){ e.preventDefault(); return; }
    const dir = path.join(app.getPath('pictures'), '水族箱'), name = path.basename(item.getFilename(), '.png').replace(/[<>:"/\\|?*]/g, '_'), fs = require('node:fs'); fs.mkdirSync(dir, { recursive:true });
    let file = path.join(dir, `${name}.png`); for(let i=2;fs.existsSync(file);i++) file = path.join(dir, `${name} (${i}).png`); item.setSavePath(file);
  });
  win.webContents.setWindowOpenHandler(() => ({ action:'deny' }));
  for(const event of ['will-navigate','will-redirect']) win.webContents.on(event, (e, url) => { if(!local(e.url ?? url)) e.preventDefault(); });
  // 默认菜单（autoHideMenuBar 只是藏起来）的“切换全屏”也绑在 F11 上：不拦下菜单快捷键就会切两次，闪一下又回原样
  win.webContents.on('before-input-event', (e, i) => { if(i.key!=='F11') return; e.preventDefault(); if(i.type==='keyDown' && !i.isAutoRepeat) win.setFullScreen(!win.isFullScreen()); });
  const start = `app://tank/${QUERY ?? (last.scene ? `?scene=${last.scene}` : '')}`;
  // 开发时可以直接看到被测机位，只在首次打开时定位，之后照常操作和切缸。
  const solo = app.isPackaged ? undefined : process.argv.find(a=>a.startsWith('--cam='))?.slice(6);
  if(TEST || solo!==undefined) win.webContents.once('did-finish-load', async () => {
    const frames = Math.min(36000,Math.max(30,Number.parseInt(process.argv.find(a=>a.startsWith('--frames='))?.slice(9) ?? '',10) || 180));
    // 开发版切镜测试复用取图脚本的机位。场景名和窗口记录用同一个校验。
    const views = [];
    if(process.argv.includes('--tour') || solo!==undefined){
      const fs = require('node:fs'), tools = path.join(__dirname, '..', 'tools');
      const scene = state.sceneOf(start) ?? 'classic';
      const own = path.join(tools, 'cams', scene+'.json');
      const table = JSON.parse(fs.readFileSync(path.join(tools,'cams.json'),'utf8'));
      if(fs.existsSync(own)) Object.assign(table,JSON.parse(fs.readFileSync(own,'utf8')));
      if(solo!==undefined && (!Object.hasOwn(table,solo) || !table[solo]?.pos || process.argv.includes('--tour'))){
        console.log(TEST ? 'SELFTEST' : 'CAMERA',JSON.stringify({ready:false,error:'--cam 需指定场景中已有的单个机位，不可与 --tour 合用'}));
        app.exit(1); return;
      }
      const names = solo ? [solo] : ['cam_hero','cam_oblique_45','cam_wood_root','cam_plant_macro','cam_substrate_cut','cam_waterline','cam_underwater_up'];
      names.forEach((name,i)=>views.push({name,cam:table[name],at:Math.floor(i*frames/names.length)}));
    }
    const r = await win.webContents.executeJavaScript(`(async()=>{
      const t0=performance.now(), wait=()=>new Promise(r=>setTimeout(r,200));
      while((!window.__dtReady || !(window.__dt?.pipe?.stats?.rendered || window.__dt?.clock?.manual)) && !window.__dtError && performance.now()-t0<60000) await wait();
      if(window.__dtError || window.__dtReady!==true || performance.now()-t0>=60000) return {ready:false,error:window.__dtError||'启动超时'};
      const {pipe,renderer,clock,def,controls,feed,ui}=window.__dt;
      // 即便几何线程初始化失败，实时模式也会按原网格继续。记录实际装入的分档，排查这种回退。
      const hasLod=window.__dt.images?.root.children.some(o=>o.geometry.userData.lods?.size>0) ?? false;
      const views=${JSON.stringify(views)};
      if(!${TEST}){
        const {name,cam}=views[0];
        window.__dt.look(cam.pos,cam.tgt,cam.fov);
        return {ready:true,scene:def.id,hasLod,name,position:window.__dt.camera.position.toArray()};
      }
      // 自检沿用正常帧循环，按成功提交的场景帧计时，避免把空的 rAF 回调记成出帧。
      if(clock.manual) return {ready:false,error:'自检需要正常帧循环'};
      const t=[], n=${frames}, raw=pipe.render, loading=performance.now()-t0, exercise=${process.argv.includes('--exercise')};
      const slow=[], speed=controls?.autoRotateSpeed, lights=${process.argv.includes('--lights')};
      let next=0;
      if(views.length) controls.maxPolarAngle=Math.PI; // 与 perf.py 一致，允许测试机位下潜
      // 只在采样首尾向 GPU 插入完成通知，中途不等待，不改变正常队列的深度。
      const completed=()=>renderer.backend.device.queue.onSubmittedWorkDone().then(()=>performance.now());
      let warm=60, last=0, cached=0, firstDone, lastDone;
      pipe.render=(...args)=>{
        raw(...args);
        const now=performance.now();
        if(warm>0){ warm--; if(!warm) firstDone=completed(); }
        else if(t.length<n){
          const dt=now-last;
          const view=views[next-1];
          if(view && t.length===view.at) view.position=window.__dt.camera.position.toArray();
          t.push(dt);
          if(t.length===n) lastDone=completed();
          if(pipe.stats.cached) cached++;
          if(dt>25 && slow.length<12) slow.push([t.length,Math.round(dt*10)/10,pipe.stats.cached]);
        }
        if(!warm && views[next]?.at===t.length) window.__dt.pose(views[next++].cam);
        // 在计时区间内投喂、环绕、反向再松手，覆盖阻尼尾端重新生成静态深度的那一帧。
        if(exercise && !warm && t.length<n){
          if(!t.length) feed.drop(0,0.4,{seed:85});
          controls.autoRotate=t.length<n*0.65;
          controls.autoRotateSpeed=4*Math.cos(Math.PI*t.length/(n*0.65));
        }
        // 只改本次自检的灯光，不触发界面写存档。
        if(lights && !warm && t.length<n){
          if(!t.length) ui.director.pick('dusk');
          if(t.length===Math.floor(n/3)) ui.director.pick('night');
          if(t.length===Math.floor(2*n/3)) ui.director.pick('day');
        }
        last=now;
      };
      while(t.length<n && !window.__dtError && performance.now()-t0-loading<Math.max(60000,n*250)) await wait();
      pipe.render=raw;
      if(exercise){ controls.autoRotate=false; controls.autoRotateSpeed=speed; }
      if(t.length<n) return {ready:false,error:window.__dtError||'渲染超时'};
      const [start,end]=await Promise.all([firstDone,lastDone]);
      // 计时结束后才整理分段数据，便于对比机器热起来前后的表现。
      const timings=values=>{
        const sorted=values.slice().sort((a,b)=>a-b), total=values.reduce((sum,v)=>sum+v,0), count=values.length;
        return {frames:count,frameMs:sorted[Math.floor(count/2)],p95:sorted[Math.floor(count*0.95)],p99:sorted[Math.floor(count*0.99)],
          max:sorted[count-1],fps:1000*count/total,over25:values.filter(v=>v>25).length};
      };
      const blocks=[], canvas=renderer.domElement;
      if(n>3600) for(let i=0;i<n;i+=3600) blocks.push(timings(t.slice(i,i+3600)));
      const tour=views.map(({name,cam,position,at},i)=>{
        const segment=t.slice(at,views[i+1]?.at ?? n);
        return {name,position,drift:Math.hypot(...position.map((x,j)=>x-cam.pos[j])),...timings(segment),first:timings(segment.slice(0,24))};
      });
      return {ready:true,scene:def.id,hasLod,live:pipe.mode?.live,cached:pipe.stats.cached,loading,exercise,lights,cachedFrames:cached,slow,tour,
        ...timings(t),blocks,completedFps:1000*n/(end-start),size:[canvas.width,canvas.height],
        working:[pipe.targets.g.width,pipe.targets.g.height],ua:navigator.userAgent.match(/Electron\\/[\\d.]+/)[0]};
    })()`);
    if(!TEST){ console.log('CAMERA',JSON.stringify(r)); return; }
    r.fullRequested = fullTest;
    r.fullscreen = simple ? win.isSimpleFullScreen() : win.isFullScreen();
    r.bounds = win.getContentBounds();
    r.displays = screen.getAllDisplays().map(d=>[d.size.width,d.size.height,d.scaleFactor]);
    console.log('SELFTEST', JSON.stringify(r));
    if(r.ready) require('node:fs').writeFileSync(path.join(DIST, 'selftest.png'), (await win.webContents.capturePage()).toPNG());
    app.exit(r.ready ? 0 : 1);
  });
  win.loadURL(start);
});
app.on('window-all-closed', () => app.quit());
