# 桌面水族箱（WebGPU + TSL）

九个室内缸：经典混养、荷兰草缸、珊瑚礁、岩组、苔石山、悠然、灰色山脉、锦鲤石庭、江南园林。四处自然水域：睡莲池塘（`?scene=lotus`，水面约 5.2×3.6 米）、林间小河（`?scene=river`，约 7.8 米长、两米来宽，有水流）、山间溪流（`?scene=stream`，约 6.8 米长，有急滩和白水）和大户外池塘（`?scene=outdoor`，水面约 6.1×3.9 米，石砌岸，有松、枫和石灯）。

three 与 vite 用仓库根目录的依赖，鱼群模拟和底层工具在 `src/core/`。加缸、加资产的约定见 [CONTRACTS.md](CONTRACTS.md)，画面出问题先查[视觉故障速查](../docs/reference/visual-faults.md)。

## 运行

```bash
cd desktop
npm install          # Electron 与减面工具
npm run assets       # 下载扫描原件→ 加工 → 减面 → 石、木、草、珊瑚 → 审计；需要 Python + Pillow + numpy，木、草、珊瑚和新版鱼还要 Blender 5.3（环境变量 BLENDER 指定路径）
npm run dev          # http://127.0.0.1:5195/?scene=reef ，需要支持 WebGPU 的 Chrome / Edge；不带参数是经典混养
npm run install:local     # 构建并装到本机，桌面放图标；更新就是再跑一次。改安装位置设 AQ_INSTALL，默认 %LOCALAPPDATA%\Programs\Aquarium
python -X utf8 tools/portable/build.py     # 把装好的那一版做成单个 exe 放到桌面，第一次打开解到 %LOCALAPPDATA%\AquariumPortable；加 --small 压到 1 GB 以内
npm run build && npm run shell     # 不安装，直接开桌面壳，F11 全屏
```

装好的程序双击桌面图标就开，记得上次的缸、窗口和是否全屏。造景、灯光和窗口状态都在 `%APPDATA%\aquarium-desktop`，更新不影响它们，`npm run shell` 也共用这一份。最小化时停止渲染，再点图标只会把已开的窗口叫到前面。卸载时删掉安装目录和桌面图标。

装完用 `python -X utf8 tools/app.py check` 走一遍全屏、关掉再开、把每口缸都打开一次（约 2 分钟，用临时存档）。`tools/app.py soak --hours 4` 长开并每分钟记内存、显存、温度和帧时，`--switch 1` 改成每分钟换一口缸，`--busy` 开着声音（静音播放）每分钟撒食、敲玻璃、逗鱼、认鱼。

资产来源和许可见[署名与许可](../CREDITS.md)，清单是 `assets.manifest.json` 和各构建目录里的 `sources.json` / `manifest.json`。原件和产物都不入 Git。

### Apple Silicon 上的实时观看

在仓库根目录执行 `npm --prefix desktop run build` 和 `npm --prefix desktop run shell`。本机已有 `desktop/public/assets` 时可以直接构建。Windows 的安装和便携打包命令不用于 macOS。

WebGPU 报告 Apple 显卡且浏览器可用逻辑核心数不超过 8 时，桌面版默认使用实时重建。其他设备沿用原画，测试缸保持原有路径。可用 `npm --prefix desktop run shell -- '--query=?scene=classic&quality=full'` 对照原画，改为 `quality=live` 可指定实时观看。带查询参数启动时不改窗口记录。

右侧“声音”和“拍照”之间的按钮显示当前画质“流畅”或“原画”。流畅模式使用实时重建。点一下即可切换，键盘聚焦后也可按回车或空格。切换时保留镜头、鱼群和灯光。换缸沿用当前选择，重新启动按设备或启动参数选择。编辑时按钮移到编辑栏顶部，小窗口仍显示画质文字。拍照期间选了新画质，拍完再应用。

实时观看保留设备像素比、全部鱼和原模拟。大窗口中，背景每帧取约 33.7 万个光照样本。针叶草超过一万株的密植缸和室内缸近景使用 25.6 万个样本。两者都按 4×4 亚像素位置轮换，再按速度回投到显示网格。游鱼、透明鱼鳍、悬浮微粒、饲料和气泡在水体投影内独立渲染。镜头靠近或进入水下时鱼体变大，运动层随之调整采样密度。进入水下还会缩小近景的散焦半径。

播放时，悬浮微粒按折射后的投影面积和自身景深连续分摊到邻近像素，漂到缸边循环时短暂渐隐、渐显。面片的四个顶点共用粒心判断入射面，在光栅化前裁掉其他玻璃面上的重复投影。微粒接收阴影，不向灯的深度图写入不透明点。实时重建分别读取鱼和造景的遮挡，在背景波面偏移后合成，避免倒影带动眼前的微粒。原画在景深后、泛光前合成，景深图的后两个通道保留鱼鳍的加权反深度和覆盖率。拍照和材质诊断保留球面网格，和播放使用同一组 620 颗微粒的种子、轨迹和半径。

实时鱼层在设备允许每个着色阶段采样 17 张纹理时分开读取静物缓存和当前深度。只支持 16 张时，鱼层沿用转镜时的四邻点深度插值。微粒的绘制只需 14 张，两种设备上都能独立读取缓存。预热时缓存和本帧深度暂时指向同一纹理，切换的绑定要用 `uniformTexture`，避免 three 在编译时合并。

水面、动植物和光照逐帧更新。砂粒按投影大小选网格。实时模式下直视前玻璃时，按折射后的深度排除整箱都在取景框外的底砂。视野内的网格、粒数和材质保持不变。普通室内缸只在转镜时对细粒和小叶草毯进一步简化，停稳后恢复细节并复用静物的几何缓冲。密植缸和自然水域分 16 帧填充缓存，避免停下时集中重绘。切镜和编辑会清掉历史。快速移动时细草、砂粒和水面细纹会比原画柔和，停稳后逐渐恢复。点“拍照”会暂时切回原画，拍完恢复观看模式。

### 在本机测帧率

先关掉其他鱼缸，等构建、取图和重负载任务结束。以下命令从仓库根目录运行。前后两次空闲检查都通过才采信结果。

```bash
python desktop/tools/quiet.py &&
npm --prefix desktop run shell:test -- --full-window-test --frames=840 --exercise --lights '--query=?scene=river' &&
python desktop/tools/quiet.py
```

自检等首帧在 GPU 完成，再预热 60 帧，在正常动画循环里按渲染提交计时。`fps` 是提交帧率，`completedFps` 按首尾两次 GPU 队列完成通知计算，均不代表显示器实际扫描次数。`frameMs`、`p95`、`p99`、`max` 是相邻提交的间隔，单位为毫秒，`over25` 统计超过 25 毫秒的次数。去掉 `--exercise` 可取消投喂和往返转镜，去掉 `--lights` 可取消昼夜切换。加 `--full-window-test` 请求全屏，以输出中的 `fullscreen` 和 `size` 为准。

在开发仓库中可单独用 `--tour --frames=1260` 连切 7 个取图机位，每个机位 180 帧。`tour` 逐段记录提交间隔、切入后前 24 帧的统计 `first` 和首帧相机位置误差 `drift`。测试会临时放宽仰视限位，检查平时从缸外看不到的水下视角。检查固定机位时去掉 `--exercise`，避免自动环绕改变相机位置。用 `--tour --exercise --frames=2100` 可测投喂后持续转镜时的近景负载。前 65% 的时间在转动，水草特写和沉木机位均在其中，后段包含阻尼和静止。此时 `drift` 包含镜头运动量。

贴近水下海葵时，可用 `npm --prefix desktop run shell:test -- --cam=cam_anemone_close --frames=900 '--query=?scene=reef'` 在实际窗口测一个指定机位。换成 `cam_anemone_side` 测侧面，另加 `--full-window-test` 测占满屏幕的窗口。`--cam` 不能与 `--tour` 同用。自检和指定机位启动时，`hasLod` 标出缸内网格是否已装入分档索引。实时礁缸中如果为 `false`，先查几何线程是否加载成功，回退到原网格后 `live` 仍为 `true`。测量前后同样运行 `quiet.py`。

在开发仓库中直接运行 `npm --prefix desktop run shell -- --cam=cam_anemone_side '--query=?scene=reef'` 可打开可操作的侧面特写。只在启动时定位一次，不套用测量灯光，不接管后续操作。普通启动和安装包不受影响。

长测可用 `--frames=36000`，在 60 帧附近约需 10 分钟。超过 3600 帧会另列 `blocks`，每 3600 帧一段，保留不足一段的尾帧。分段只在结束后统计，便于排查持续运行时的掉帧。

macOS 诊断用的 Python 环境需装 Playwright、NumPy、Pillow，抗闪烁另需 OpenCV。没有系统 Chrome 时用 `python -m playwright install chromium` 安装测试浏览器。使用 `tools/shoot.py`、`tools/perf.py` 可传 `--quality full` 或 `--quality live`。Apple 统一内存的本机结果不进入 Windows 独显 4K 门禁。

在 `tools/perf.py` 中用 `--modes official` 测正常循环，加 `--orbit --feed` 可查交互负载。另选 `--breakdown 1440x780,2880x1560` 统计实际绘制量和 GPU 时间戳，或用 `--cost` 逐项跳过通道比较吞吐量。`--cost --no-cache` 每帧重画静物，便于区分转镜与静止时的开销。`--cost --cost-at 3850` 先将模拟推进 3850 帧，再保持鱼群位置不变，便于复查游鱼贴近镜头时的负载。这几项诊断含手动步进，只用于定位瓶颈。

检查细密的横纹、竖纹或斜纹时，可用 `python desktop/tools/tiling.py --grid 640x400 --crop 504 378 1764 684 改前.png 改后.png`。用自检的 `working` 填入背景宽高，裁剪参数依次为左、上、宽、高。输出以 8 位灰度级表示采样网格附近的亮度振幅，和同机位原画一起看。它只用于定位重复纹理，不参与 T2.2 判定。

运行 `npm --prefix desktop run smoke -- --scene classic --motion --photo` 可同时看连续三帧，并在正常播放时点击拍照，检查原画输出和拍完后的恢复。常规取图、帧率和 T6.2 抗闪烁默认跟随设备。`tools/fishshot.py` 的鱼种特写默认用原画，加 `--quality live` 可复核实时观看时的鳍膜与遮挡。需要逐像素对齐几何缓冲和标签的量具使用原画。

用 `npm --prefix desktop run smoke -- --scene reef --switch-quality full --photo` 从原画启动，点击切到流畅，再按回车切回原画。把 `full` 换成 `live` 可复验反方向。工具核对按钮文字、切换提示、工作网格、时钟、场景对象和镜头，保留三张含工具栏的截图及拍照结果。

## 看缸时能做什么

主栏首项显示当前水景，点开后按水族箱和自然水域分组选缸。短窗口里部分文字收为图标，悬停可看功能。用键盘打开灯光面板会把焦点移到面板里，Esc 关闭并还焦。启动缺资产、设备不可用或首帧失败会给出原因和重新加载按钮。

- 点一条鱼：出识鱼卡，写着名字、这一条多长、水层、食性和一句习性。
- 识鱼卡上的“跟随”：镜头推近，一直跟着这条鱼。跟的时候照样能拖动转视角、滚轮缩放、喂食、调灯、拍照，点另一条鱼可以换着跟。按底部的“停止”或 Esc，镜头回到原来的位置。
- 点水里：撒一撮鱼食。主栏的“喂食”也一样。
- 快速点两下：敲玻璃，鱼会惊散，几秒后平静。
- 主栏“逗鱼”：光标变成一粒光，鱼会追着玩。再点一次或按 Esc 收起。
- 灯光面板里的“溶氧”：水草见光产氧，读数跟着灯走。光够强、水里的氧接近饱和以后，叶子上零星挂起小气泡，偶尔有几颗升到水面，关灯后慢慢停。不想看气泡就关掉“叶面气泡”，读数照旧。有水草的八口水族箱才有，珊瑚礁和自然水域没有。
- 主栏“声音”：水声、吃食声，默认关，记得上次开没开。
- 点“流畅”或“原画”切换画质。流畅模式优先保证帧率，原画模式按完整画布尺寸渲染，帧率可能降低。
- 主栏“帧率”：跟随显示器（默认）、80 帧、60 帧三选一，记得上次的选择。旁边的“显示帧率”在左上角显示实际画出来的帧数，每半秒更新一次。
- 主栏“拍照”：存一张 4K 图，不带界面。装好的程序存到“图片\水族箱”，浏览器里存到下载目录。

睡莲池塘、林间小河、山间溪流和大户外池塘是自然水域，俯身往下看，没有玻璃和灯架，有几处不同：快速点两下是拍水；“灯光”换成“天色”，有白天、傍晚、月夜和跟随时间；声音是风声加偶尔一滴水，小河和溪流另有流水声，鱼食也会顺水漂走；点在岸上没有反应；暂时不能编辑造景。

## 结构

| 文件 | 职责 |
| --- | --- |
| `optics.js` `images.js` | 平板折射：把水下顶点搬到视位置，每个入射面 × 镜像面一张像，一个 pass 画完；水草、青苔按箱、鱼按条剔除。自然水域的河床和大石另按水线拆索引，水上、水下的像各画各的一半 |
| `gbuffer.js` | 只写几何与材质属性的材质；法线贴图、双面叶片、速度向量 |
| `realtime/` | 按投影选择网格、静态几何缓存、游鱼运动层、分相重建与水波滤波。原画镜头不动时，静物按 16 个抖动相位各存一份几何，4K 约占 2.7 GB 显存，画布再大就不存。显示尺寸见 `__dt.pipe.display.value`，背景工作尺寸见 `__dt.F.res.value`。投影、成片和 `inspectPixel` 的输入使用画布坐标，通道回读使用各自的工作网格 |
| `passes.wgsl.js` `pipeline.js` | 光照（PCSS、透射、焦散）→ SSGI / 体积光 → 合成 → 水与玻璃界面 → TAA → AgX → 操作界面的玻璃 |
| `gi.js` `voxelize.js` | 体素场 + 辐照度探针，多次反弹，缸内与室内各一组 |
| `waves.js` `lamps.js` | 水面波谱、焦散图和灯具深度图。实时观看时室内三灯轮换叠加动态投影，修改照明或造景时刷新全部投影 |
| `bc.js` | 加载期在 GPU 上把贴图压成 BC7 / BC5。直接写入各级 mip，同批同尺寸贴图复用临时缓冲 |
| `nature/` `shells/bank.js` | 自然水域：太阳与程序天空（`sun.js` `sky.js` `shade.wgsl.js`）、池底连着岸的高度场（`ground.js`）、睡莲（`lily.js`）、岸边草木和滩石（`flora.js` `scatter.js`，小石子由 `coarse.js` 减面）、庭院的树、石灯和压岸石（`garden.js`）。有水流的场景写 `land.flow`，另有流速图（`current.js`）、河面波纹（`riffle.js`）、白水（`foam.js`，`flow.foam` 写了才有）、顺流的水草（`weed.js`）和漂着的落叶（`drift.js`）。`ranges.js` 给原画的倒影步进备一套深度范围金字塔，用来跳过碰不到东西的一段。`dims.js` 的 `WATERS` 登记水体尺寸，`OPEN` 为真时光学、灯光和界面走水面俯看的分支；九缸编出的着色器和没有这条分支时逐字相同 |
| `warm.js` | 首帧前并行编译渲染管线，预热时跳过绘制与计算。升级 three 时复核 r187 WebGPU 后端的 `createRenderPipeline` 任务数组、管线错误标记和 `draw` 钩子 |
| `dof.js` | 景深：f/8 口径，容差内完全锐利，只柔化极近 / 极远 |
| `scenes/` `library.js` | 九个水族箱和四处自然水域的布局数据（纯数据，字段说明在 `schema.js`）；资产、水草物种与软体的登记 |
| `shells/` `room.js` | 六种缸型（缸框、柜、灯、水里的固定件）、缸背、室内 |
| `aquascape.js` `build/` | 按布局建底床、石木、珊瑚、水草、苔藓，并给出避障实体、洞和海葵位置 |
| `fish.js` `fish/` | 鱼群视图、零穿模碰撞、花纹；小丑鱼守海葵，粗网格为它保留触手间隙，精细碰撞保留每根触手和口盘，给随流摆动的软珊瑚留出与模型缩放一致的摆幅。巡游的快慢和去处在 `tempo.js`，转弯、到边拐弯和相遇让位在 `helm.js`，追食在 `pursuit.js`，各鱼种的动作参数在 `world.js` 的 `MOVE`（`stroke` 是尾尖摆幅，`pulse` 是摆几下滑一段的节奏），按真鱼实测拟合的体轴波形在 `species.js` 的 `wave`；其中 `hinge` 定转弯时哪一段弯，头骨不弯，弯曲从身体中段传到尾巴，尾段晚弯多少存在摆尾相位的整数部分（`body.js` 的 `pack`） |
| `light/` | 缸灯：`rig.js` 灯状态的唯一写入口（改灯只走 `light.set`，不直接写 uniform）、`spectrum.js` 光谱、`presets.js` 预设与存档清洗、`schedule.js` 光周期、`director.js` 控制器、`panel.js` 面板、`dock.js` 面板打开时给它让位、`probe.js` `photometry.js` `meter.js` 测光 |
| `oxygen.js` `pearls.js` `core/oxygen.js` | 水草产氧：草丛顶上的光强 → 溶氧 → 叶面冒多少泡（`F.pearl`）。系数都在 `core/oxygen.js`，是估算。跟随时间按整天的曲线取值，手动选灯时水里快 60 倍，验收页直接取这盏灯长时间照下去的样子。气泡挂在受光、露在外面的叶片上，编辑造景后重挑，物件名沿用 `bubble` |
| `glass/` `icons.js` | 液态玻璃界面：`pass.js` 折射通道（成片之后，只画界面那一块）、`stage.js` 把 DOM 位置变成玻璃形状、`motion.js` 弹簧与形变（纯函数）；主栏图标 |
| `pace.js` `speed.js` | 主循环节拍和“帧率”面板。节拍用刷新回调给的时刻，限帧时挑离预定时刻最近的那次刷新画，其余跳过；速度按实际经过的时间走，换挡不变快慢 |
| `ui.js` `editor.js` `pick.js` `store.js` `feed.js` | 界面、编辑、折射拾取、存档（`aquarium.desktop.v1`）、喂食。青麒麟不吃人工饲料 |
| `play.js` `sound.js` `lure.js` `photo.js` | 陪伴：点击分派与敲玻璃、合成的环境声、逗鱼光点、4K 拍照。识鱼卡在 `fish/card.js`，资料在 `fish/facts.js` |
| `follow.js` | 跟随一条鱼的镜头，以及自然水域注视点的范围 |
| `debug.js` | `window.__dt`：机位、定格、通道剥离、计时、退回开场状态（`fish/rewind.js`） |

## 日光预设

日光和作息白天的室内光均为 42%，水草 36%、珊瑚 32%、黄昏 18%、深海蓝 6%、夜灯 3.5%。日光保留白通道满功率，礁缸另用冷白滤色 `[0.80, 0.92, 1]`，不额外激发荧光。

日光、水草、珊瑚和作息白天按场景基础曝光的 80% 输出（中式两缸 1.84，其余 2.0），镜头杂散光取画面均值的 0.5%，AgX 前减缓暗部反差。跟随主灯的背光板按原光量的 72% 输出，独立调节仍用全量程。晨昏过渡时这些参数随灯渐变。验收页开场也用日光，通道量测用未滤色的白光基准。

正式复测整套日光基准时用 `verify.py` 跑 T6.1，并用 `lighting.py --save-ref` 另存九缸全机位。与旧参照比较会出现预期差异，保留原图，后续用 `--ref` 对照同版日光。具体命令见下方开发与验收流程。

## 容易踩的坑

- 桌面壳一启动就退出、没有任何提示（代码 0x80000003）：看 `icacls node_modules\electron\dist\electron.exe` 里有没有 `Low Mandatory Level`。有些沙箱会给整个项目目录加这个标签，exe 就以低权限运行，Chromium 起不来。`shell/start.cjs` 会打印恢复命令；重装 `node_modules` 后要再执行一次。
- 缸内物件加在 `tank.group` 上，`createImages` 之后才加的不会出现在画面里（只有影子）。
- 会动的物件放 `DYN_LAYER`；静物移动后要调 `lamps.invalidate()` 重画静态阴影。
- 一次绘制最多 8 个顶点缓冲，逐实例数据要并进交错缓冲（见 `fish.js`）。
- 半分辨率 pass 取全分辨率纹素时，用 `uv * res - 0.5` 取整。直接取整会落在边界上，出现横条。
- 首帧前会先空走两帧来编译着色器，之后状态全部退回。给 `pipe.render` 里加新的跨帧状态时，也要能退回（`main.js` 里 `warm` 那一行），否则正式第一帧会变。`?nowarm` 可关掉预编译做对照。
- 跨水线的物件目前会在水线处被拉伸，因为折射按顶点是否在水下判断。

## 开发与验收流程

整缸突出鱼。原画保留微距细节，流畅模式可适度简化，两档先消除闪烁、卡顿和拖影。

**日常快速定位，交付前查到微距和逐帧。** 迭代时按下表选与改动相关的一行。先在真实场景看正常距离和速度，再放大受影响部位，逐帧复查关键动作。视角可超过日常操作范围。能复现的缺陷不会因为拉远后看不到而通过。通道剥离和精确量测按问题选用。

| 现在要看什么 | 在 desktop 目录运行 | 看完就能决定什么 |
| --- | --- | --- |
| L0 光照、折射、水面、曝光、通用着色器 | `npm run smoke` | 校准缸中灰阶、色卡、跨水线标柱、焦散是否正常 |
| L0 一种鱼的造型、贴图、透明鳍 | `npm run smoke -- clown --turn` | 正面、斜面、侧面、尾后、背、腹六格里轮廓和材质是否自然。可换 `cardinal`、`angelfish` 等鱼种 ID，`--base` 指定改前目录，`--ref` 拼上实拍，`--coat` 换花色 |
| L1 一批改动已完成，或涉及造景、遮挡、鱼群 | `npm run smoke -- --scene reef` | 选受影响的一口真实缸，看主机位中是否融入环境。加 `--motion` 看半秒内三帧的变化 |
| L1 界面或操作 | `npm run dev` 后打开真实缸，操作改过的控件 | 检查实际玻璃背景、输入和布局。只改界面无需跑鱼和光学 |
| L2 定稿或明确的高风险改动 | 按下方索引选择 `check.py` 的真实缸检查 | 只跑相关专项 |

**怎么审。** 发现破绽记录场景、视角、动作和帧位，修后回看同一镜头。改尾鳍先看目标鱼，改抢食直接在原缸复现，改灯光先看色卡再看受影响的缸。无需每次重测所有鱼、做十档速度扫描。三帧拼图只用于扫视，判断穿插、抖动、拖尾要回看片段或连续帧。

**怎么跑。** Windows 下安装仓库根目录的 npm 依赖，Python 需要 numpy、Pillow、Playwright，机器上需要支持 WebGPU 的 Chrome。PowerShell 用 `npm.cmd`。工具复用 5195 上的 Vite，没有时自动临时启动。调试页和显卡排队沿用下方常驻机制，追加 `--fresh` 可强制新开。输出在 `../.tmp/smoke/<目标>/<时间>/`。先看 `view.png`，同一 URL、机位与 GPU 下对比上次成功帧，任一通道差值超过 8 的像素计为变化，有变化才生成左旧右新的 `compare.jpg`。变化比例仅供定位。另有 `metadata.json` 和按需生成的 `motion.png`。失败返回非零，预览不读写正式验收缓存。

**测试缸只限开发服务。** `npm run dev` 后可打开[光学校准缸](http://127.0.0.1:5195/?scene=gym_optics)或[单鱼缸](http://127.0.0.1:5195/?scene=gym_fish&species=angelfish)，追加 `&freeze=1` 定格。两个缸共用无框缸、常量色室内材质和程序化环境。光学缸无需生成桌面资产。单鱼缸只需指定鱼的成品，默认宝莲灯，交互时原地摆尾。鱼的贴图压缩、实际灯光、水波、折射、GI、TAA 和景深保留。L0 取图锁定 960×540，定姿渲染四帧后读取成片和线性缓冲，再关焦散或隐藏鱼做对照。L1 用真实资产、主机位和 32 帧模拟。测试缸不进九缸菜单、正式构建或验收缓存，不能据此判断最终色调、群游、抗闪烁和性能。

流程借鉴 [Unreal Engine 的快速冒烟和内容压力测试分工](https://dev.epicgames.com/documentation/en-us/unreal-engine/automation-test-framework-in-unreal-engine)与 [Unity 的固定场景、相机和参考图测试示例](https://github.com/Unity-Technologies/Graphics-Test-Framework-Examples/blob/master/Assets/Tests/GraphicTest.cs)。这里把可见变化交给人判断，自动阻断仅用于明确的技术故障。

启动、内存、界面取图和故障注入见 [experience.py 操作说明](../docs/reference/toolchain-tests.md#生产构建对照与异常测试)。`load.py` 通过真实换缸按钮测冷、热加载和首次操作。`perf.py` 的分项差值会受到其他通道影响，其中 `gbuffer` 只去掉缸内折射像，缸外物件仍然绘制。

### 真实缸复核与专项诊断索引

按问题选用。下表各项相互独立，耗时沿用早期实测，随硬件和缓存状态变化。

| 什么时候 | 跑什么 | 用时或输出 |
| --- | --- | --- |
| 需要指定相机或渲染通道 | `shoot.py`、`fishshot.py`、`fishmove.py`（走常驻页面，见下） | 没改代码约 2.6 秒，改了代码约 9 秒 |
| 核对鳍内细纹 | 用 `fishshot.py` 同机位、同花色加 `--profile --parts --fmt png --kinds side,front,tail`，再运行 `python tools/finoptics.py detail 改前目录 改后目录 明细.json` | 只对照两次共同可见的鳍面 |
| 查鱼的特定角度 | `python -X utf8 tools/fishshot.py <目录> --ids cardinal --fish cardinal:2 --kinds side,mouth,tail,belly --make --sheet` | 合成加四个机位，宝莲灯约 7 秒、鳑鲏约 12 秒。`--coats 0,3 --base <改前目录>` 逐个花色拍，并拼改前改后。`--ref 实拍.jpg` 拼上实拍，`--sway` 让鱼慢转，比改动处的帧间跳动，每个花色多几秒。`--parts` 另存各机位成片同帧的部位图（0 躯干、1 至 5 鳍、6 眼、255 背景）。`--profile` 另存侧面眼心与逐列背线 |
| 追查网格与贴图 | `python -X utf8 scripts/fish/measure.py cardinal bitterling --sheet`：只读网格与贴图，对照扫描 / 照片与文献（F2.1、F2.2 鳍条与膜厚、F3.1、F3.2、F3.4） | 不开页面，几秒一种 |
| 定位渲染问题 | `python -X utf8 tools/fishgate.py cardinal`（鳑鲏加 `--scene ashy`）：灰鱼对灰球、关灯与减半、转身色变、眼睛视差、白底黑底鳍缘、贴玻璃、最大弯曲、个体差异（F2.2、F2.3、F3.3、F4.1、F4.2、F5.1、F5.2）。`--only light,rim` 只跑几项；`--bad` 用同一把尺子量故意做坏的版本，每条都必须抓住 | 结果与图在 `.tmp/fish/<种>/gate.json`、`gate/` |
| 检查鱼游开后的历史残留 | `python -X utf8 tools/fishmove.py ../.tmp/鱼后背景 --scene ashy --id panda --history --fresh`（桌面服务默认 5195），十档各测一次静止背景重露。两类重露都只查当前没有前向膜覆盖的像素。`exposed` 指上帧有膜或非零速度档、当前 3×3 速度全零的像素，`missed` 是未从第 1 帧重积的数量。`slow` 与 `slowMissed` 查九宫格有运动、最大速度低于 0.25 px/帧，且上帧有膜或旧档下界超过该最大速度两倍的候选点及漏清数。运行时打印的取证目录保存 `history-main-*.npz` 和补拍的 `history-extra-*.npz`，可将 `old`、`now`、`vel`、`size` 传给 `history_reset` 离线复核。静止重露合计无样本或两类任一漏清返回非零，仍须按 F5.3 另查边缘残影 ≤ 4 px 和网点 ≤ 6 级。JSON 的 `ghost` 和 `noise` 保留原始精度，判定前不取整。加 `--pair` 会按相同抖动相位再走一遍无鱼画面，报 `nofish`（无鱼也有的差异）、`synced`（对同步无鱼）和 `fishTrail`（同时不同于冻结与同步两张无鱼图，才算鱼留下的）。这三项只作归因，不顶替 `ghost` | 4K，保留参照图和 JSON |
| 看整缸的动态 | `python -X utf8 tools/film.py <输出.mp4> donha --amp 0 --zoom 1.45 --sec 75 --feed 60`，机位不动、缸占满画面，第 60 秒撒食 |
| 鱼的习性不对劲，先看数 | `python -X utf8 tools/habit.py`（巡游：离底、间距、快慢、掉头、仰俯、摇头和急转、鳍）或 `habit.py feed`（吃掉几粒、剩几粒），只跑模拟，九缸约两分半 |
| 需要连续动作或阶段审片 | `python -X utf8 tools/fishclip.py <目录> --id cardinal`（鳑鲏加 `--scene ashy`）跟拍一条鱼，录巡航、急转、抢食各 3 秒，加 `--measure` 只量身轴仰俯角和吃食效率；四视角与通道图用 `fishshot.py --kinds side,top,front,backlit --views albedo,normal,roughness,transmission` 拍（规格 4.2） | 1080p60 视频，每种约 1 分钟 |
| 底栖鱼在岩台或砂面是否自然 | `python -X utf8 tools/habit.py forage --scenes reef,classic --sec 180` 看青麒麟、熊猫鼠贴近砂面与硬景的时间、开口、换点、身轴与整鱼定格。 | 每 10 秒一组，逐尾结果写入 `forage.json` |
| 判断吞食和饵料穿身 | `python -X utf8 tools/habit.py feed --scenes classic,ashy --seeds 3 --contact` 逐帧查未吞食的颗粒。入口后另看嘴部近景 | 每轮 20 秒，模拟时间 |
| 对照两版的自主反应 | `python -X utf8 tools/fishclip.py <目录> --scene yururi --id guppy --event lure --index 0 --start 100 --at 30 --sec 4.5 --point 1.202232 1.206330 0.3633`。可选 `cruise`、`tap`、`lure`、`feed`，加 `--trace-only` 选时刻，`--wide` 保留主机位。对两份独立服务分别指定 `--port`，固定个体、起拍、落点、种子和颗粒数。 | 每版 60 帧/秒及同名逐帧 JSON |
| 叠合生成侧图和实景 | 两版用 `fishshot.py --coats 0 --kinds side --profile --parts --fmt png` 取同尺寸定姿图，再用 `python -X utf8 tools/colorstats.py <改后> <改前> --skin koi --plate <独立输出目录>` | 生成图、改前、改后三联图和共同可见的鱼皮色样 |
| 先选跟拍个体和开场时间 | `python -X utf8 tools/fishclip.py <目录> --scene reef --scout 1080 --size 1024x640`。读取 `reef-paths.json`，每 6 帧一个 `rows`，依照 `fish` 中的鱼种和个体顺序，每尾记录位置、大小、四元数。推演时略过绘制，只供选镜。最终录制另开页面，完整绘制预热和巡游。 |
| 两版按同一段真实游姿录制 | `python -X utf8 tools/fishclip.py <目录> --scene reef --id clown --index 3 --sec 4 --fill 0.45 --size 1536x960 --port 5195 --pair-port 5196`，两个端口分别指向当前和改前的桌面版本。当前页自由巡游，另一页逐帧重放同样的相机、鱼群实例及口部数据，绘制后读回核对。输出两段无字原片和一份带帧数、取景编号与轨迹摘要的记录。只用于看外观，不能用来判断两版自由游动的路线是否相同。 |
| 对照两侧花纹和双尾 | `python -X utf8 tools/fishclip.py <目录> --scene pond --id koi --index 2 --turntable --sec 4 --fill 0.66`。同一个体原地转一圈，改前改后用相同的参数。换琉金用 `--scene garden --id gold --index 2 --fill 0.55` | 1080p60，定姿摆尾，只用于看外观，实拍步态另看自由巡游 |
| 要看鱼贴玻璃、穿过明暗交界（规格 T5.2、T6.3） | `python -X utf8 tools/fishevent.py <目录> glass --scene classic --id cardinal`，第二个参数换成 `light` 看穿影；鱼不肯靠近玻璃时加 `--feed`，往前玻璃边撒食引过来 | 先空跑一分钟找时机，再跟拍 4 秒，并量轮廓黑线、双影、鱼与背景的明暗。只报数和出图，结论由人看。一段约 2 分钟 |
| 多机位或裁切复核 | `python -X utf8 tools/check.py quick [场景]` | 一缸约 28 秒（合并开页前 51 秒），九缸约 1.9 分钟 |
| 灯光或面板专项 | `python -X utf8 tools/lighting.py --scene reef`（`--only L2.1,L4.1` 只跑几条，`--save-ref` / `--ref 目录` 比默认画面）；`python -X utf8 tools/lightpanel.py --scene reef` 操作面板，`--day` 另走完 60 秒预览 | 灯光条款 L1–L5，约 1.5 分钟；面板约 30 秒。两个都要先开着页面服务（`--port`） |
| 跟随镜头 | `python -X utf8 tools/follow.py 证据目录 --scene planted --fish angelfish`，点鱼、跟随、转视角、放手走一遍，逐帧记鱼离画面中心多远；`--w 3840 --h 2160` 看 4K 帧间隔 |
| 真实缸全条款检查 | `python -X utf8 tools/check.py full`，哪条过期跑哪条 | 一缸约 1 分钟，九缸全跑约 5.3 分钟 |
| 改动可能拖慢渲染，先摸底 | `python -X utf8 tools/check.py perf --top 3 [场景]`，只测最慢的 3 个机位，不记缓存 | 一缸约 20 秒，独占显卡 |
| 定稿 | `python -X utf8 tools/check.py perf` | 独占显卡，逐缸跑场景机位和各鱼种的八个特写 |
| 改了 TAA、后处理、着色器、水草或颗粒，当次就跑 | `python -X utf8 tools/check.py flicker --fast` | 三缸约 45 秒，九缸都能跑。桌面版改前对改后，自动挑代码受影响的缸，超过三口只跑经典、水草、珊瑚三口代表缸，其余列名留到定稿。基准默认是 HEAD，源码没有未提交的改动时取上一个提交，`--base 提交号` 可指定。报“可疑”时打开给出的连续帧图，上排改前、下排改后。鱼的动作改了就只能比全屏统计，输出会注明。只改素材时代码没变，不会自动挑缸，改用 `fishshot.py --sway`。只作提示，不记缓存，不能当正式结论 |
| 动过鱼、水草、颗粒、着色器、TAA 或后处理，定稿时 | `python -X utf8 tools/check.py flicker [场景] [--base 提交]` | 桌面版改前对改后，13 口缸都能测。三帧一组逐组比，环绕段另算光流。日常定位可设 AQ_FLOW_STRIDE=5，抽样不记正式结果 |

- `check.py` 自己打快照、起服务、三路并行，测试期间可以继续改源码。没改到的缸直接沿用上次结果：只改一口缸，其余八缸不重跑；只改注释，什么都不重跑。改公共代码时 `quick` 只跑经典、珊瑚礁、岩组三口代表缸，其余留给 `full`。
- 资产也按缸算：改一件只有珊瑚礁用的珊瑚，只有珊瑚礁要重测；改共享室内资产会影响九缸，改鱼模型只影响加载该模型的缸。名单由 `tools/scene-assets.mjs` 从 `sceneAssets(def)` 与缸型的 `surfaces` 导出。加载资产只走 `assets.js` 与 `main.js`：别处出现加载器、名单导不出或目录对不上，就退回按全部资产算；页面实际请求了名单外的资产，那次结果不记缓存并打印出来。
- `quick` 保留为多机位复核，在新开的页面上先取图，再跑全机位 T6.1。原画取图后退回开场状态复用页面，实时取图后另开原画页对齐像素。T6.1 与 `full` 里的是同一条，结果互相沿用。
- 自然水域没有缸、柜、灯架和墙，漏光、反弹、灯带半影、水线、缸面波纹这些条款没有可测的东西。`check.py` 对它只取图、跑 T6.1 和零穿模，不算作豁免。
- 汇总分三类：**通过**、**已知豁免（已核验边界）**、**新增未过 / 出错（阻断）**。默认只有第三类返回 1；加 `--strict` 按原始条款全绿才返回 0。`--plan` 会列出要跑的项和沿用结论的分类。
- `quick` 给出四机位拼图 `.tmp/check/<场景>.jpg` 和每个机位变化的像素比例。变化是 0 的图不用看；不该变的机位变了，就是误伤。
- 一次攒几处改动再测，别改一行测一遍。同一缸的多个机位写进一条命令，页面只开一次。
- 显卡排队是自动的：取图、验收各占一个槽，性能测试等别人都停下再独占。锁在主检出的 `.tmp/locks/`，各 worktree 共用，不要改回系统临时目录。不要再手工套 `slot.py`，也不用人为错开时间。
- 完整的 `check.py perf` 自动给 `perf.py` 加 `--fish`。场景机位照常记录在 `data`，`fish.views` 按鱼种和规格 4.1 机位另记预热 60 帧后的 240 个间隔。用正常帧循环固定被拍个体，保留同伴，沿用中位 ≤ 12.0 ms、P95 ≤ 16.6 ms。`fish.textures` 按实载的 GPU 纹理去重，逐级计算包括末级压缩块的字节数，单缸上限 300 MB（十进制），不含驱动分配对齐。`--top` 只测原场景机位。
- 性能开测前先看环境（`tools/quiet.py`，可单独运行）：显卡核心或显存带宽占用超过 15%、处理器占用超过 35%、当前供电方式下处理器限频、有 Blender / ffmpeg / Electron 等重负载进程，都会在约 3 秒内退出并写明原因；读不到数据也算不安静。测完再看一次，中途变忙同样作废。普通浏览器不按进程名拦，靠占用率兜底。`--allow-dirty-env` 可以硬跑看个大概，`perf.json` 里 `eligible` 恒为 `false`，`check.py` 不记缓存并归为阻断。
- 性能默认只测正式循环。超标要查原因时，先用 `perf.py --ablate --cams <机位>` 看哪个环节、哪类物件占时间，再用 `perf.py --modes official,manual,gpu`。

### 常驻页面

验收用的调试接口：`__dt.set({ plain:1 })` 把重做过的鱼换成 18% 灰素模（2 = 连鳍也拿掉）；`__dt.gauge('ball', { p, r })` / `__dt.gauge('card', { p, w, h, glow })` 放灰球或白 / 黑底板，`null` 收起，只在验收页（bare）有；`await __dt.posed(id, { amp, bend, cyc, flap, … })` 在显卡上按渲染同一段步态代码摆姿态，读回模型坐标的顶点。

`smoke` 与调试取图不用每次开浏览器：`tools/live.py` 让一个 Chrome 一直开着（端口 9333，`AQ_LIVE_PORT` 可改），各工具连上去接着用。

| 改了什么 | 页面怎么办 |
| --- | --- |
| 没改 | 退回开场状态，直接拍 |
| 代码、素材；上次出错；用过 `--js` | 整页刷新 |

- 两种情况都与新开一页逐像素相同（2026-12-17 实测，最大差 0）。靠的是 `__dt.mark()` / `__dt.reset()`：鱼群模拟、随机数、相机、灯影、GI、水面一起退回。以后给每帧循环加新的跨帧状态，也要能在 `reset()` 里退回。
- 不做模块热更新：改着色器总要重建管线，热替换容易留下旧状态，图就不可信，而整页刷新只要约 6 秒。
- 验收与性能测试不走常驻页面，照旧新开干净页面，开跑前会先关掉它让出显存。怀疑常驻页面时加 `--fresh` 对照；手动关用 `python -X utf8 tools/live.py stop`。30 分钟没人用，页面自己清空。
- 鱼的合成脚本有 cv2 就用（`.tmp/stones/lib` 或系统里的），没有就走 numpy，慢一到两倍，结果只差舍入。

### 鱼模

页面里的鱼都是离线建好的独立模型，做法、参数和重建命令见 [scripts/fish/README.md](scripts/fish/README.md)。改完一种鱼先跑 `npm run smoke -- <鱼种> --turn`，看正面、斜面、侧面、尾后、背、腹六格。

要查鳍尖在摆动时的翻折，在 desktop 目录运行以下命令。第一步在开发服务中回读每个花色连续 30 帧的实际鳍面顶点，第二步用 Blender 查一尾。省略 `--kinds ""` 会同时拍摄机位图。

```sh
python tools/fishshot.py ../.tmp/fin-poses --scene garden --ids gold --coats 0,1,2,3,4,5 --kinds "" --fin-poses --fresh
blender -b --factory-startup --python-exit-code 1 -P scripts/fish/fincheck.py -- ../.tmp/fin-poses/fin-gold-c2.npz
```

`tools/fishslice.py` 查白模、光学四联、关 TAA / 景深后的竖纹和姿态。`driver.py` 的 `STRICT` 列出按更严口径量的鱼种：`fishmove.py` 对它们要求 4K 十速 `--pair --history`，另判自身残影 ≤2.5 px、网点 ≤3 级和重露漏清为零。要核实残影位置可加 `--layers`，取证目录下的 `layers-*.npz` 会保存两帧有鱼图、两帧无鱼图、轮廓、取图矩形和速度。

独立模型按当帧姿态先分离鱼身，再检查吻端和饵料的接触。未吞食的颗粒要同时避开附近各尾鱼的碰撞体。浮料直径为 0.7–1 mm，沉底片为 1.2–1.6 mm，后者能从熊猫鼠的口须之间进入。绑定了嘴部的颗粒在 1/8 秒内跟随吻端进入口腔，期间保持原尺寸。

琉金和兰寿可以混入逐顶点的动作文件（`.assets-src/ryukin-motion.bin`、`ranchu-motion.bin`，格式见 [motion.py](scripts/fish/motion.py)）。仓库不带这两份文件，没有时用程序步态。

### 鱼类工具的读数

`fishgate.py --only light` 需要四个位置各六个方向的亮度比都在 0.90–1.10，背向光照在缸内反拍。旧正面机位用 `--only light_original` 对照。`color` 同时保留屏幕分区和同一片皮肤的辅助读数，后者按反光贴图与正侧面权重配准。两者分歧时要检查转身遮挡和光源，保留原始结果。`vary` 按成品躯干展开图复核花纹。

### 定位固定镜头下的珊瑚拖影

实时观看珊瑚礁时，镜头停稳后，海葵、海扇和皮革珊瑚逐帧在与静物对齐的细网格上画轮廓、材质和速度。只画可见折射像覆盖的矩形。灯光仍随背景分相采样，按深度、法线和底色在同一表面重建细节。触手即使只挪了半个像素也按实际位移查上一帧。新露出的背景从邻近的静物恢复。亮度渐变时灯光逐帧更新，镜头和底色矩阵不变就保留细网格。转镜、无需放大的小窗口和原画沿用原路径。

背板贴着软珊瑚的地方，景深和跨帧滤波有可能把前景色带到水里。重建的底图和细节图在此处都用本帧的背板光线。细节图用透明度通道的 254 标记这片背板，普通背板为 255。重建时按背景深度筛选邻域，逐帧更新水色，防止触手挪开后留下旧亮度。相邻样本同时包含摆动前景和背板时，稍微拉开最终输出的四个采样点，减轻轮廓台阶。颜色历史里保留原始细节。

几何线程在已有的分档完成后，重排软珊瑚和倒影的三角面，让共享顶点的面相邻，重复利用顶点摆动和投影的计算结果。合批水草只在每个品种各自的分档内排序，保留原件的分段边界。每个面的顶点编号和顺序、各档面数、法线和贴图都不变。桌面壳中只有这个线程允许执行本地 WebAssembly。

固定机位时，动态层复用水草和针叶草在各面玻璃上可见的分箱。分箱留有摆动余量，着色器仍逐帧计算叶片的形变、速度和投影。相机、入射面、种植位置或草毯网格切换后，重新计算可见范围。

随水流摆动的软珊瑚采用固定在灯投影里的阴影采样盘。材质把标记写在 `gNor.w` 的符号位，着色和粗糙度视图都读绝对值。先用 `gMat.w` 识别鱼皮，再看负号。鱼皮上的负号表示单独启用的暖色素层，其余表面的负号才表示软珊瑚。硬珊瑚即使透射率相同也走普通半影采样。软珊瑚用五个近处样本估计遮挡距离，按距离调节半影宽度，再连续比较阴影深度。大窗口实时重建取 12 个样本，原画取 24 个。这样贴近触手时，投影的明暗不会随屏幕上的随机采样格排成小点。鱼皮、鳍膜和微粒保留各自的光照处理。

在 desktop 目录运行，先启动 5195 端口的开发服务。下面的坐标对应 2880×1560 的海葵近景，分别框住触手尖和交叉处。

```bash
python tools/flicker_fast.py ../.tmp/sway-live --scene reef --port 5195 --size 2880x1560 --sway cam_plant_macro --lead 182 --crop 1310 288 522 230 --crop 1203 485 627 350 --quality live
python tools/flicker_fast.py ../.tmp/sway-full --scene reef --port 5195 --size 2880x1560 --sway cam_plant_macro --lead 182 --crop 1310 288 522 230 --crop 1203 485 627 350 --quality full
```

`--lead` 先额外推进指定帧数。接着预热 40 帧，记录 40 帧，保存末帧后让鱼和饲料的前后姿态相同，在这个时刻重复渲染 96 次。每张 `sway-序号.png` 按从左到右、从上到下排列最后七帧和定格参照。看轮廓、交叠和遮挡后新露出的背景，配合 `sway.json` 里三帧二阶差分的 P99 与跳变率排查闪动。

`edgeRatio` 是运动帧梯度在定格图梯度上的投影比例，接近 1 表示同向边缘强度接近，可能超过 1。无边缘时为 null。`error` 是平均灰度绝对差。不同版本各自的定格图也可能有差异。跨版本时，把上面命令打印的带时间戳的目录传给 `python tools/flicker_fast.py --compare-sway 原画目录 改前目录 改后目录`，统一和第一份定格图比。尺寸、机位、回放轨迹、时钟或水流不一致会报错。这些局部数据用于定位，整段抗闪烁仍按 T6.2 检查。

要回看原速摆动，可用 `python tools/film.py sway.mp4 reef --cam cam_plant_macro --amp 0 --sec 3.5 --quality live --size 2880x1560 --crop 1184 256 672 480 --crf 14`。它先按整张画布渲染再裁切，保留实际观看时的投影、景深和采样密度。默认仍录 1920×1080 原画，输出按每秒 60 帧播放，不能用视频时长推算机器帧率。

### 水下特写里的外轮廓浅边

看右上方粉色触手与蓝色水体的交界。用同一镜头、光照和时间拍摄实时画面和原画，比较触手挪开后蓝水里是否残留一条浅色轮廓。

```sh
python tools/flicker_fast.py ../.tmp/rim-live --scene reef --port 5195 --size 2880x1560 --quality live --sway cam_anemone_side --lead 58 --crop 1724 166 532 336 --crop 1695 544 438 265
python tools/flicker_fast.py ../.tmp/rim-full --scene reef --port 5195 --size 2880x1560 --quality full --sway cam_anemone_side --lead 58 --crop 1724 166 532 336 --crop 1695 544 438 265
```

用上文的 `--compare-sway`，先传原画目录，再传各版实时目录。`blueRim` 在原画定格图上选取蓝色区域（B > G > R），只测距边缘 3 到 10 像素、半径 3 像素内灰度起伏不超过 10 级的水体。它报告运动末帧相对原画多出的灰度均值、P99 和样本数，缺少样本时为 null。`ridge99` 用半径 4 像素的白顶帽滤波统计窄亮线的灰度增量 P99，帮助区分整片水色偏亮和局部多出一条边。这些诊断只用于蓝背景。还要对照 `moving.png` 和连续帧，留意游鱼、微粒和光照变化。

### 水下特写里的阴影网格

贴近海葵，镜头不动，让触手继续摆动。用两个机位分别看前后触手交叠的暗部，以及右上长触手底部由绿过渡到粉的区域。先在 `desktop` 目录启动 5195 端口的开发服务，再运行下列命令。保持整张画布大小，`--crop` 只裁取分析区。

```sh
python tools/flicker_fast.py ../.tmp/anemone-close --scene reef --port 5195 --size 2880x1560 --quality live --sway cam_anemone_close --lead 148 --crop 1540 928 166 46 --crop 1373 627 112 59
python tools/flicker_fast.py ../.tmp/anemone-side --scene reef --port 5195 --size 2880x1560 --quality live --sway cam_anemone_side --lead 58 --crop 1830 339 231 61 --crop 1638 877 156 55
```

粉色珊瑚下方的悬台用 `cam_reef_ledge`。先看平整的背光面，再看石孔和珊瑚交界，核对去掉点阵后是否还保留自然明暗。可将下列命令打印出的原画、实时目录依次传给 `--compare-sway`。

```sh
python tools/flicker_fast.py ../.tmp/ledge-full --scene reef --port 5195 --size 2000x1252 --quality full --sway cam_reef_ledge --lead 32 --crop 520 418 280 98 --crop 693 426 120 72 --crop 434 343 170 64
python tools/flicker_fast.py ../.tmp/ledge-live --scene reef --port 5195 --size 2000x1252 --quality live --sway cam_reef_ledge --lead 32 --crop 520 418 280 98 --crop 693 426 120 72 --crop 434 343 170 64
```

隔着前玻璃复查同一块石面用 `cam_reef_glass`，右侧小礁用 `cam_reef_flank`，硬珊瑚背面用 `cam_reef_branch`。从同一初始状态按相同顺序取图，再选一块平整区域看连续帧。

```sh
python tools/shoot.py ../.tmp/shadow-live cam_reef_glass,cam_reef_flank,cam_reef_branch --scene reef --size 2000x1252 --frames 55 --fmt png --fresh --quality live
python tools/shoot.py ../.tmp/shadow-full cam_reef_glass,cam_reef_flank,cam_reef_branch --scene reef --size 2000x1252 --frames 55 --fmt png --fresh --quality full
python tools/flicker_fast.py --scan-spots ../.tmp/shadow-live ../.tmp/shadow-full
python tools/flicker_fast.py ../.tmp/shadow-side --scene reef --port 5195 --size 2000x1252 --quality live --sway cam_reef_flank --lead 112 --crop 1282 896 96 64 --crop 1126 807 312 188
```

`--scan-spots` 也可用同画质的改前、改后图。两目录的 PNG 文件名和画布大小必须一致。每幅图给出至多三个互不重叠的 96×64 候选框，按第一组比第二组多出的点状明暗排序。每点最多计 8 级，避免一颗亮粒盖过一片细点。选框只用于定位。原画也可能漏掉接触阴影，要对照岩层、叶脉和投影的位置复核。

上面第二个机位的 `--lead 112` 来自两次取图，每次推进 55 帧，出图时再推进 1 帧。要检查水光移到另一处时的表现，可将它改为 560。换机位顺序时也要调整推进帧数，再用相同的回放轨迹比较。

室内缸的石面、硬珊瑚和叶片可能紧贴遮挡物。外圈全亮或全暗时仍要复核内圈，否则旋转采样盘会漏掉接触阴影，分相重建后出现规则网点。实时直视时，主灯用 5 个样本搜索遮挡、7 个样本估计半影，侧灯分别用 3 个和 4 个。下潜靠近礁缸不透光静物时，约从 44 厘米到 30 厘米逐步提高到每盏灯 12 个搜索样本和 20 个半影样本。原画保留原有采样数并复核内圈。倒影、鱼和软珊瑚各自沿用原来的采样方式。

亮面上另一类格纹来自不同相位记录了不同时刻的焦散。实时近景中，先按直射和环境光的占比从细节图分离瞬时水光，再在工作分辨率上单独平滑，显示时乘回。AgX 会压缩亮部，白砂和浅色石面要按底图亮度减小分离强度，否则亮斑里会出现反向斜纹。远景、虚焦区、水面和镜像不做这种分离。

用草缸的近景检查暗叶和亮砂。下例在 2000×1252 的实时画面中按 639×400 的背景网格检查局部周期，换分辨率时要用对应的工作尺寸。

```sh
python tools/shoot.py ../.tmp/light-live cam_broadleaf,cam_sand_light --scene planted --size 2000x1252 --frames 55 --fmt png --fresh --quality live
python tools/shoot.py ../.tmp/light-full cam_broadleaf,cam_sand_light --scene planted --size 2000x1252 --frames 55 --fmt png --fresh --quality full
python tools/tiling.py --grid 639x400 --scan ../.tmp/light-live/cam_sand_light.png ../.tmp/light-full/cam_sand_light.png
```

`--scan` 在第一张图中找横、竖、斜向的局部网纹，后面可再加同条件的改前图。按每个框比所有参照多出的振幅列出前三处，`peaks` 与输入顺序一致。只用于选框，细砂本身和高反差边缘也会有峰值。再用 `--crop 1446 554 192 144` 比较同一片白砂，检查连续帧，并在 2880×1800 下看侧面小礁、宽叶以及转镜中的远景白砂。

若虚焦灰石上也能看到淡格子，用经典混养的 `cam_sandup`。在 2880×1800 下用 `--sway cam_sandup --lead 224 --crop 156 156 254 235` 取连续帧，再对输出的 `moving.png` 和 `held.png` 用 `tiling.py --grid 640x400 --crop 156 156 254 235`。即便景深已经把画面合成到固定网格，轮流更新显示像素也会把水光排成格子。弥散圆半径在 0.45 到 0.85 个工作像素之间时逐渐改为逐帧跟随底图。转镜时先限制回投颜色与当前底图的偏差，再加快跟随。清晰区域、珊瑚轮廓和鳍膜沿用各自的处理。

转镜要单独检查。下面的命令先在同一机位预热，再由 −5° 转到 5°。运行时需要画布宽高各为工作网格的两倍以上。工具读取实际工作尺寸，输出 40 帧中的局部网纹峰值、峰值所在帧和附近八帧。重复指定 `--crop` 可以同时看石面和砂砾。

```sh
python tools/flicker_fast.py ../.tmp/stone-orbit --scene classic --port 5195 --size 2880x1800 --quality live --orbit cam_sandup --crop 156 156 254 235 --crop 938 676 192 144 --crop 658 1390 192 144
```

`orbit.json` 的 `raw` 是未补偿运动的三帧差分。改变遮挡后，砂砾明暗对比增大也会让这一项上升。复查时对齐同一轨迹，核对高采样阴影和光流补偿后的连续帧，保留原有快查与 T6.2 判定。

固定的点阵也可能躲过跨帧差分。`sway.json` 的 `spots` 汇总 40 帧中每个像素比约 3 像素外一圈都亮或都暗的幅度，给出灰度级的 P99 和最大值。离线 `--compare-sway` 只统计各版运动末帧。任何一边不足 7 像素时为 null。选同一块平整的背光面，同时看原图、定格和连续帧。鱼鳞、微粒和真实的细小纹理也能产生极值，这项诊断不设验收线。

固定镜头的亮度变化接近 P99 分界时，可先运行 `python tools/flicker_fast.py ../.tmp/reef-fixed --port 5195 --scene reef --fixed cam_hero`。按 T6.2 的时钟和预热取 180 帧，`fixed.json` 同时保留前 60 帧和全段的三帧二阶差分直方图。不计算光流和环绕，不写入终验缓存。

### 定位单颗悬浮微粒闪烁

在 desktop 目录运行，先启动 5195 端口的开发服务。按实际画布大小复查，可用 `--quality live` 或 `--quality full` 指定模式。默认跟随设备。

```bash
python tools/flicker_fast.py --scene reef --port 5195 --size 2880x1560 --motes cam_hero
```

两次回放只切换微粒显隐。各自应用机位指定的灯光，预热 40 帧，再取 40 帧，核对鱼群、机位和时钟摘要。可用 `--motes cam_coral_blue` 和 `--motes cam_coral_white` 核对珊瑚蓝光和白光。`motes.png` 从上往下分别是正常画面、隐藏微粒、两者绝对差放大四倍。每行八帧。默认定位跳变最大的点，追加 `--spot 1905 573 34` 可复查同一位置。坐标从左上角起，帧号从零起。

`motes.json` 中的 `peak.level` 是相邻帧在一像素范围内配对后，微粒对比度的最大跳变。`over20` 统计超过 20 灰度级的像素次，两项均排除邻域背景变化超过 3 级的位置。`contrast` 是每帧全图微粒绝对差总和的平均值，配合原图检查微粒是否仍然可见。这些读数用于定位，正式抗闪烁判定仍按 T6.2。

### T6.2 抗闪烁

在 desktop 目录运行。正式检查默认测试经典混养、荷兰草缸和珊瑚礁。每个机位预热 60 帧，固定段的前 60 帧和完整 180 帧分开统计，两个 30° 环绕段分别用 60 和 180 帧。正式光流步幅为 1，分别覆盖 58 和 178 组三帧。用环境变量 AQ_FLOW_STRIDE 抽样时，只有原始差分仍逐帧统计，抽样结果不写入正式验收缓存。

1. 运行 `python -X utf8 tools/check.py flicker classic --base <改前的提交>`。工具从该提交构建改前页面，素材两边都用现在的。不写 `--base` 时取 HEAD，没有未提交的改动时取上一个提交。改前改后代码相同会报错，不给结论。
2. 改后先跑，记下每条鱼逐帧的实例分量、机位和时间，改前页面再锁定同一批姿态画一遍，时钟差超过 1e-6 秒就报错。鱼种或数量变了没法锁定，`lacks` 会列出，两边各游各的，只比全屏统计。
3. 通过条件：跳变像素低于 1%；P99 的整数级不高于改前，或带小数的 `level` 涨幅不超过画面反差的增幅。固定段看原始值，不算光流，环绕段看光流补偿值。增幅 `gain` 取固定 180 帧平均图上相邻像素差的 P90 之比，最小为 1。先平均再取差，逐帧乱闪会互相抵消，抬不高它。跳变门槛不随反差放宽。改前的压缩残差每缸每机位存一份在 `.tmp/check/flicker-base/`，改前提交、素材和鱼的轨迹都没变时直接读回。

需要分离仿真差异时，先保留独立模拟的两次原始结果。对当前构建运行 `python -X utf8 tools/verify.py ../.tmp/locked T6.2 --scene classic --port 5195 --base-port <改前服务端口> --replay <改前目录>`，再用 `compare_flicker.py` 对比。改前目录必须有完整回放，且场景、环境和素材一致。程序先核对文件摘要，再核对绘制时重新读出的姿态、机位与时间。锁定姿态只用于诊断渲染，不能证明两个版本的仿真一致。

要比两次已有的证据目录，用 `python -X utf8 tools/compare_flicker.py <目录一> <目录二>`，它不扣除反差增幅。

每段的 `diagnostics` 同时记录改后 current 和改前 baseline 的光流有效覆盖、共同有效区分数与共同区域判定 commonPassed（无交集时省略）。invalidJumps 是跟踪失败区内的原始跳变数，shareOfJumpsExcluded 是它占全部原始跳变的比例。光流无效可能源于遮挡或配准失败。local 标出 64×64 屏幕块的最高跳变占比、左上角像素坐标和同一块连续达到 1% 的最长组数。帧号从 0 起，指三帧中最后一帧。原始片段 JSON 保留逐组记录。这些诊断用于定位回看，不能证明运动就是闪烁，也不能替代正式门槛。

### 已知豁免

登记在 `tools/waivers.json`，精确到（缸，条款），原因、前提和量到的数见[已登记的豁免](../docs/reference/waivers.md)。`fishmove.py` 判残影 ≤ 4 px，超线返回非零；登记过例外的鱼要加 `--pair` 才能核验。

单项工具（都在 `tools/`）：

```bash
python tools/shoot.py <目录> all --scene reef   # 各缸机位在 tools/cams/<场景>.json，没写的沿用 cams.json（池塘的镜头不许下水，要自己写全）；--view albedo|normal|roughness|indirect 出通道图
python tools/verify.py <目录> [项,项]           # 规格里可量化的条款；--self-check 验证检查本身能抓住反例
python tools/perf.py <输出目录>                 # 4K 帧耗时
python -X utf8 tools/load.py                    # 切缸与加载耗时、首次操作的卡顿；九缸两轮约 4 分钟，独占显卡
python tools/quiet.py                           # 现在的环境能不能测性能
python -X utf8 -m unittest discover -s tools    # 工具自己的单测，也随 Vitest 跑
python tools/passes.py cam_hero                # 逐 pass 分项
python tools/film.py <输出.mp4> <场景>          # 10 秒环绕视频，一段约 34 秒，三段同时录共 52 秒
python -X utf8 tools/shader_lookup.py "焦散"    # 离线检索 1,000 份 GLSL 图形学研究（支持中英文词条与 --group / --list-groups）
python -X utf8 tools/colorstats.py <渲染图> <实拍图>  # 输出亮度分位、RGB 均值、环形主色相角与饱和度差（smoke --turn --ref 默认输出，fishshot 加 --color-diff）
```
