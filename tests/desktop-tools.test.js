import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { runInNewContext } from 'node:vm';
import { describe, expect, it, vi } from 'vitest';
import { BoxGeometry, Matrix4, Mesh, PlaneGeometry, Vector3 } from 'three';
import { float, vec3 } from 'three/tsl';
import { gMaterial } from '../desktop/src/gbuffer.js';
import { hasEmission, isBackStrip, isLampPlane } from '../desktop/src/debug.js';
import { HX, HZ, TH, WY } from '../desktop/src/dims.js';
import { LAMP_Y } from '../desktop/src/lamps.js';
import { SCENES, SCENE_NAMES } from '../desktop/src/scenes/index.js';
import { gymScene } from '../desktop/src/scenes/gym.js';
import { sceneAssets } from '../desktop/src/library.js';
import { controls, meshTest } from '../desktop/tools/capsule.js';
import { SHARED, dirsOf, exportNeeds, strayLoads } from '../desktop/tools/scene-assets.mjs';

it('开发缸不进菜单和正式验收，造景零模型，单鱼只依赖自己的模型',()=>{
  for(const id of ['gym_optics','gym_fish']){
    expect(SCENES).not.toHaveProperty(id);
    expect(SCENE_NAMES).not.toHaveProperty(id);
    const def = gymScene(id,'clown'), assets = sceneAssets(def);
    expect(assets.models).toEqual([]);
    expect(assets.fish).toEqual(id==='gym_optics' ? [] : ['fish_clown']);
    expect(def.fish).toEqual(id==='gym_optics' ? {} : { clown:1 });
  }
  expect(()=>sceneAssets(gymScene('gym_fish','typo'))).toThrow(/没有这种鱼/);
});

it('未出现在相机内的非灯具也要识别发光编码，粗糙度为 1 不是灯',()=>{
  const albedo = vec3(.5);
  expect(hasEmission(gMaterial({ albedo, rough:float(1) }))).toBe(false);
  expect(hasEmission(gMaterial({ albedo, emissive:float(.01) }))).toBe(true);
});

it('光源按尺寸与位置关系认：灯面、背光条算，墙面、地面、挪了位的板不算',()=>{
  const plane = (w,h,[x,y,z],turn=0) => { const m = new Mesh(new PlaneGeometry(w,h)); m.position.set(x,y,z); m.rotation.x = turn; return m; };
  expect(isBackStrip(plane(HX*2,TH-WY,[0,(TH+WY)/2,-HZ]))).toBe(true);
  expect(isBackStrip(plane(HX*2,TH-WY,[0,(TH+WY)/2,-HZ-0.1]))).toBe(false);
  expect(isBackStrip(plane(40,14,[0,4,-HZ]))).toBe(false);
  expect(isLampPlane(plane(1.04,0.22,[1.38,LAMP_Y+0.004,0.02],Math.PI/2))).toBe(true);
  expect(isLampPlane(plane(40,14,[0,LAMP_Y,-1.35]))).toBe(false);
});

describe('桌面验收的胶囊与网格相交',()=>{
  it('端点在外的穿透、擦边和完全包含都不能漏掉',()=>{
    expect(controls()).toEqual({ 净空:true, 中段穿石:false, 胶囊擦边:false, 深入内部:false });
  });
  it('按物件矩阵变换加密网格，并限制到有限线段',()=>{
    const hit = meshTest(new BoxGeometry(2,2,2,4,4,4),new Matrix4().makeScale(2,1,1).setPosition(5,0,0));
    expect(hit(new Vector3(),new Vector3(2,0,0),.1)).toBe(false);
    expect(hit(new Vector3(),new Vector3(2.95,0,0),.1)).toBe(true);
    expect(hit(new Vector3(4,0,0),new Vector3(6,0,0),.1)).toBe(true);
  });
});

function shell(argv=['--selftest'],saved=null,taken=[],runtime=null){
  const require = createRequire(import.meta.url);
  const handlers = {}, exit = vi.fn(), capturePage = vi.fn(()=>({ toPNG:()=>new Uint8Array() }));
  const windows = [], loads = [], writes = [], made = [], result = vi.fn(), simpleFullScreen = vi.fn();
  const electron = {
    app:{ commandLine:{ appendSwitch(){} }, whenReady:()=>({ then:f=>f() }), on:(name,f)=>{ handlers['app:'+name]=f; }, exit, quit:vi.fn(), getPath:name=>name==='pictures' ? 'pics' : 'data', requestSingleInstanceLock:()=>true },
    screen:{ getAllDisplays:()=>[{ workArea:{ x:0, y:0, width:2560, height:1400 },size:{width:2560,height:1440},scaleFactor:1 }] },
    protocol:{ registerSchemesAsPrivileged(){}, handle:(name,f)=>{ handlers[name]=f; } },
    net:{ fetch:async()=>new Response('ok') },
    BrowserWindow:class {
      constructor(o){ windows.push(o); }
      once(name,f){ this.on(name,f); }
      on(name,f){ handlers['win:'+name]=f; }
      show(){ this.shown=true; }
      setSimpleFullScreen(value){ simpleFullScreen(value); this.simple=this.shown && value; }
      isSimpleFullScreen(){ return !!this.simple; }
      loadURL(url){ loads.push(url); }
      isFullScreen(){ return false; }
      isMaximized(){ return false; }
      getNormalBounds(){ return { x:10, y:20, width:1200, height:700 }; }
      getContentBounds(){ return { x:0, y:0, width:1440, height:780 }; }
      webContents = {
        session:{ on:(name,f)=>{ handlers['session:'+name]=f; } },
        on:(name,f)=>{ handlers[name]=f; },
        once:(name,f)=>{ handlers[name]=f; },
        setWindowOpenHandler:f=>{ handlers.popup=f; },
        executeJavaScript:code=>{
          let time = 0;
          const window = runtime ? { __dtReady:true, __dt:runtime } : {};
          return runInNewContext(code,{ window, navigator:{userAgent:'Electron/45.5.0'}, performance:{ now:()=>time },
            setTimeout:f=>{ time+=runtime ? 1000/60 : 200; runtime?.pipe.render(); f(); } });
        },
        capturePage,
      };
    },
  };
  const code = readFileSync(new URL('../desktop/shell/main.cjs',import.meta.url),'utf8');
  const disk = { mkdirSync:dir=>made.push(dir), existsSync:file=>taken.includes(file.replaceAll('\\','/')), writeFileSync:vi.fn() };
  const state = require('../desktop/shell/state.cjs'), memory = { ...state, read:()=>saved, write:(file,data)=>writes.push(data) };
  runInNewContext(code,{ require:name=>name==='electron' ? electron : name==='./state.cjs' ? memory : name==='node:fs' ? { ...require(name), ...disk } : require(name), __dirname:fileURLToPath(new URL('../desktop/shell/',import.meta.url)),
    process:{ argv, platform:runtime?.platform }, console:{ log:result }, URL, Headers, Response });
  return { handlers, exit, capturePage, windows, loads, writes, made, result, simpleFullScreen };
}

describe('桌面壳边界',()=>{
  it('只向 app://tank 提供资源并设置 CSP，拒绝外链',async()=>{
    const { handlers } = shell();
    for(const url of ['app://other/','app://tank:123/','app://me@tank/','app://tank/..%2Foutside']){
      expect((await handlers.app({ url })).status).toBe(403);
    }
    const page = await handlers.app({ url:'app://tank/' });
    expect(page.headers.get('content-security-policy')).toContain("script-src 'self'");
    expect(page.headers.get('content-security-policy')).not.toContain('wasm-unsafe-eval');
    for(const asset of ['lod.worker-aZ_13-6.js','other-1.js','lod.worker-x.js.html']){
      const res = await handlers.app({url:'app://tank/assets/'+asset});
      expect(res.headers.get('content-security-policy').includes('wasm-unsafe-eval')).toBe(asset==='lod.worker-aZ_13-6.js');
    }
    expect(handlers.popup({ url:'https://example.com' }).action).toBe('deny');
    const preventDefault = vi.fn();
    handlers['will-navigate']({ url:'app://other/', preventDefault });
    handlers['will-redirect']({ url:'https://example.com', preventDefault });
    expect(preventDefault).toHaveBeenCalledTimes(2);
  });
  it('等待 60 秒仍未就绪，退出失败且不截图',async()=>{
    const { handlers, exit, capturePage } = shell();
    await handlers['did-finish-load']();
    expect(exit).toHaveBeenCalledWith(1);
    expect(capturePage).not.toHaveBeenCalled();
  });
  it('macOS 自检等窗口显示后再切全屏，并如实记录结果；普通启动不受自检参数影响',async()=>{
    const runtime = {
      platform:'darwin', clock:{manual:false}, def:{id:'classic'},
      pipe:{ render:vi.fn(), stats:{rendered:true}, targets:{g:{width:734,height:459}} },
      renderer:{domElement:{width:2880,height:1800},backend:{device:{queue:{onSubmittedWorkDone:async()=>{}}}}},
    };
    const mac = shell(['--selftest','--full-window-test','--frames=30'],null,[],runtime);
    expect(mac.windows[0].fullscreen).toBeFalsy();
    expect(mac.simpleFullScreen).not.toHaveBeenCalled();
    mac.handlers['win:ready-to-show']();
    await mac.handlers['did-finish-load']();
    expect(JSON.parse(mac.result.mock.calls[0][1])).toMatchObject({fullRequested:true,fullscreen:true});
    const normal = shell(['--full-window-test'],null,[],runtime);
    normal.handlers['win:ready-to-show']();
    expect(normal.windows[0].fullscreen).toBeFalsy();
    expect(normal.simpleFullScreen).not.toHaveBeenCalled();
  });
  it('切镜测试包括切入后的首帧，用实际渲染位置检查漂移，保留不能整分的尾帧',async()=>{
    const draw=vi.fn(), done=vi.fn(async()=>{}), cuts=[];
    let position;
    const runtime = {
      clock:{manual:false}, def:{id:'donha'}, controls:{},
      pose:cam=>{ cuts.push(draw.mock.calls.length); position=cam.pos; },
      camera:{position:{toArray:()=>position}},
      pipe:{render:draw, stats:{rendered:true}, targets:{g:{width:640,height:400}}},
      renderer:{domElement:{width:2880,height:1800},backend:{device:{queue:{onSubmittedWorkDone:done}}}},
    };
    const own=fileURLToPath(new URL('../desktop/tools/cams/donha.json',import.meta.url)).replaceAll('\\','/');
    const test=shell(['--selftest','--frames=211','--tour','--query=?scene=donha'],null,[own],runtime);
    await test.handlers['did-finish-load']();
    const {tour}=JSON.parse(test.result.mock.calls[0][1]);
    expect(cuts).toEqual([60,90,120,150,180,210,240]);
    expect(tour[0]).toMatchObject({name:'cam_hero',position:[0,1.02,12.2],frames:30});
    expect(tour[6]).toMatchObject({name:'cam_underwater_up',frames:31});
    expect(tour.every(v=>v.drift===0 && v.first.frames===24)).toBe(true);
    expect(done).toHaveBeenCalledTimes(2);
  });
  it('能单测用户看到的水下海葵近景，无效机位不能悄悄改测正面',async()=>{
    let position = [0,1.15,9];
    const runtime = {
      clock:{manual:false}, def:{id:'reef'}, controls:{},
      pose:cam=>{ position=cam.pos; }, camera:{position:{toArray:()=>position}},
      images:{root:{children:[{geometry:{userData:{lods:new Map([[0,[]]])}}}]}},
      pipe:{render(){},stats:{rendered:true},targets:{g:{width:688,height:372}}},
      renderer:{domElement:{width:2880,height:1560},backend:{device:{queue:{onSubmittedWorkDone:async()=>{}}}}},
    };
    const file=fileURLToPath(new URL('../desktop/tools/cams/reef.json',import.meta.url)).replaceAll('\\','/');
    const run=name=>shell(['--selftest','--frames=120','--cam='+name,'--query=?scene=reef'],null,[file],runtime);
    const test=run('cam_anemone_close');
    await test.handlers['did-finish-load']();
    const {tour,hasLod}=JSON.parse(test.result.mock.calls[0][1]);
    expect(hasLod).toBe(true);
    expect(tour).toHaveLength(1);
    expect(tour[0]).toMatchObject({name:'cam_anemone_close',frames:120,drift:0});
    expect(tour[0].position[2]).toBeLessThan(0.5);
    const bad=run('cam_missing');
    await bad.handlers['did-finish-load']();
    expect(bad.exit).toHaveBeenCalledWith(1);
    expect(bad.capturePage).not.toHaveBeenCalled();
  });
  it('开发时可直接看海葵侧面，启动只改机位，仍可操作，不测帧也不退出',async()=>{
    const look=vi.fn(), pose=vi.fn();
    const runtime={ clock:{manual:false},def:{id:'reef'},look,pose,
      pipe:{stats:{rendered:true}},camera:{position:{toArray:()=>[0.193,1.056,0.4]}} };
    const file=fileURLToPath(new URL('../desktop/tools/cams/reef.json',import.meta.url)).replaceAll('\\','/');
    const show=shell(['--cam=cam_anemone_side','--query=?scene=reef'],null,[file],runtime);
    await show.handlers['did-finish-load']();
    expect(JSON.parse(show.result.mock.calls[0][1]).hasLod).toBe(false);
    expect(look).toHaveBeenCalledWith([0.193,1.056,0.4],[0.231,1.056,0],30);
    expect(pose).not.toHaveBeenCalled();
    expect(show.exit).not.toHaveBeenCalled();
    expect(show.capturePage).not.toHaveBeenCalled();
    expect(show.writes).toHaveLength(0);
  });
  it('长测逐段统计，尾段不足 3600 帧也保留，分段不会额外等待 GPU',async()=>{
    const done = vi.fn(async()=>{});
    const runtime = {
      clock:{manual:false}, def:{id:'classic'},
      pipe:{ render(){}, stats:{rendered:true}, targets:{g:{width:789,height:427}} },
      renderer:{domElement:{width:2880,height:1560},backend:{device:{queue:{onSubmittedWorkDone:done}}}},
    };
    const test = shell(['--selftest','--frames=3612'],null,[],runtime);
    await test.handlers['did-finish-load']();
    const report = JSON.parse(test.result.mock.calls[0][1]);
    expect(report.frames).toBe(3612);
    expect(report.blocks.map(b=>b.frames)).toEqual([3600,12]);
    for(const block of report.blocks) expect(block.fps).toBeCloseTo(60);
    expect(done).toHaveBeenCalledTimes(2);
  });
  it('跳过预热后按实际渲染计时，只在首尾等待 GPU 通知，固定步长不能冒充实测',async()=>{
    const draw = vi.fn(), done = vi.fn(async()=>{}), pick = vi.fn(), drop = vi.fn();
    const runtime = {
      clock:{manual:false}, def:{id:'river'}, controls:{autoRotateSpeed:1}, feed:{drop}, ui:{director:{pick}},
      pipe:{ render:draw, stats:{rendered:true,cached:false}, mode:{live:true}, targets:{g:{width:789,height:427}} },
      renderer:{domElement:{width:2880,height:1560},backend:{device:{queue:{onSubmittedWorkDone:done}}}},
    };
    const test = shell(['--selftest','--frames=90','--exercise','--lights','--full-window-test'],null,[],runtime);
    await test.handlers['did-finish-load']();
    expect(test.windows[0].fullscreen).toBe(true);
    expect(test.exit).toHaveBeenCalledWith(0);
    expect(test.capturePage).toHaveBeenCalledOnce();
    expect(draw).toHaveBeenCalledTimes(150);
    expect(runtime.pipe.render).toBe(draw);
    expect(done).toHaveBeenCalledTimes(2);
    expect(drop).toHaveBeenCalledOnce();
    expect(pick.mock.calls.flat()).toEqual(['dusk','night','day']);
    expect(runtime.controls).toEqual({autoRotate:false,autoRotateSpeed:1});
    const report = JSON.parse(test.result.mock.calls[0][1]);
    expect(report).toMatchObject({ready:true,scene:'river',frames:90,over25:0,size:[2880,1560],working:[789,427]});
    expect(report.fps).toBeCloseTo(60);
    expect(report.completedFps).toBeCloseTo(60);
    runtime.clock.manual = true; runtime.pipe.stats.rendered = false;
    const manual = shell(['--selftest'],null,[],runtime);
    await manual.handlers['did-finish-load']();
    expect(manual.exit).toHaveBeenCalledWith(1);
    expect(manual.capturePage).not.toHaveBeenCalled();
    expect(JSON.parse(manual.result.mock.calls[0][1]).error).toMatch(/正常帧循环/);
  });
});

describe('桌面壳存照片',()=>{
  const item = (name,url='blob:app://tank/1',type='image/png')=>({ getURL:()=>url, getMimeType:()=>type, getFilename:()=>name, setSavePath:vi.fn() });
  const saved = i=>i.setSavePath.mock.calls[0]?.[0].replaceAll('\\','/');
  it('存到“图片/水族箱”，同名加序号，不覆盖旧照片',()=>{
    const { handlers, made } = shell([],null,['pics/水族箱/珊瑚礁.png','pics/水族箱/珊瑚礁 (2).png']), save = handlers['session:will-download'];
    const first = item('珊瑚礁 2026.png'), again = item('珊瑚礁.png'); save({},first); save({},again);
    expect(saved(first)).toBe('pics/水族箱/珊瑚礁 2026.png'); expect(saved(again)).toBe('pics/水族箱/珊瑚礁 (3).png'); expect(made.length).toBeGreaterThan(0);
  });
  it('只收自己页面给的图片，文件名写不出那个目录',()=>{
    const save = shell().handlers['session:will-download'];
    for(const bad of [item('a.png','https://example.com/a.png'),item('a.exe','blob:app://tank/1','application/x-msdownload')]){
      const e = { preventDefault:vi.fn() }; save(e,bad); expect(e.preventDefault).toHaveBeenCalled(); expect(bad.setSavePath).not.toHaveBeenCalled();
    }
    const odd = item('../../a:b.png'); save({},odd); expect(saved(odd)).toBe('pics/水族箱/a_b.png');
  });
});

describe('桌面壳记住上次的缸和窗口',()=>{
  const { clean, sceneOf } = createRequire(import.meta.url)('../desktop/shell/state.cjs'), one = [{ x:0, y:0, width:2560, height:1400 }];
  it('按上次的缸和窗口打开，换缸时记下来；只记缸名，不带调试参数',()=>{
    const { windows, loads, writes, handlers } = shell([],{ scene:'reef', full:true, bounds:{ x:100, y:80, width:1400, height:800 } });
    expect(loads).toEqual(['app://tank/?scene=reef']);
    expect(windows[0]).toMatchObject({ x:100, y:80, width:1400, height:800, fullscreen:true });
    handlers['did-navigate']({},'app://tank/?scene=garden&ranchuMotion=0');
    expect(writes.at(-1)).toMatchObject({ scene:'garden', bounds:{ width:1200, height:700 } });
    handlers['did-navigate']({},'app://tank/');                    // 没写缸名的地址不冲掉记录
    expect(writes.at(-1).scene).toBe('garden');
  });
  it('自检和带参数启动不读也不改记录',()=>{
    for(const argv of [['--selftest'],['--query=?scene=pond']]){
      const { windows, writes, handlers } = shell(argv,{ scene:'reef', full:true });
      expect(windows[0].fullscreen).toBe(false);
      expect(handlers['did-navigate']).toBeUndefined(); expect(handlers['win:close']).toBeUndefined();
      expect(writes).toEqual([]);
    }
  });
  it('坏记录当第一次打开；显示器拔掉后只留大小，窗口不会开到屏幕外',()=>{
    for(const bad of [null,'x',{ scene:'../a', bounds:{ width:NaN, height:3 } },{ scene:7, bounds:[] }]) expect(clean(bad,one)).toEqual({ scene:null, full:false, max:false, bounds:null });
    expect(clean({ bounds:{ x:2700, y:50, width:1600, height:900 } },one).bounds).toEqual({ width:1600, height:900 });
    expect(clean({ bounds:{ x:-20, y:0, width:9000, height:900 } },one).bounds).toEqual({ width:2560, height:900, x:-20, y:0 });
    expect(sceneOf('app://tank/?scene=../x')).toBe(null);
    expect(sceneOf('不是地址')).toBe(null);
  });
});

describe('验收缓存的资产名单',()=>{
  it('每个场景都能导出资产名单，含共享资产与缸型贴图',async()=>{
    const { scenes, reason } = await exportNeeds();
    expect(reason).toEqual({});
    expect(Object.keys(scenes)).toEqual(Object.keys(SCENES));
    for(const dirs of Object.values(scenes)) expect(dirs).toEqual(expect.arrayContaining(SHARED));
    expect(scenes.iwagumi).toContain('textures/wood_ash');
  });
  it('名单以外的加载要认出来，注释不算；认不出的资产名直接报错',()=>{
    const fine = { 'assets.js':"new GLTFLoader()", 'main.js':'need.models.map(n=>loadModel(n)); surfNames.map(loadSurface); loadHDRI(ROOM_ENV)',
      'surface.js':'/** loadSurface 的结果 */ // assets/x\nconst a = 1;' };
    expect(strayLoads(fine)).toEqual([]);
    for(const [file,code] of [['main.js',"loadModel('stone_new')"],['world.js','new TextureLoader()'],['ui.js',"fetch('./assets/x.jpg')"],['fish/load.js','new GLTFLoader().load(url)'],['a.js','`${import.meta.env.BASE_URL}x`']])
      expect(strayLoads({ ...fine, [file]:code }),code).toEqual([file]);
    const def = { bed:{ soil:{ a:'gravel_stones' }, sand:{ a:'../x' } } };
    expect(()=>dirsOf(def,{ surfaces:[] })).toThrow('认不出的资产名');
  });
});

const python = ['python','python3'].find(p=>spawnSync(p,['--version']).status===0);
it.skipIf(!python)('验收工具的 Python 单测：缓存粒度、环境守卫、豁免核验、流程退出码',()=>{
  const r = spawnSync(python,['-X','utf8','-m','unittest','discover','-s','desktop/tools'],{ encoding:'utf8' });
  expect(r.status,r.stderr).toBe(0);
  expect(r.stderr).toMatch(/Ran [1-9]\d* tests/);
},60000);
