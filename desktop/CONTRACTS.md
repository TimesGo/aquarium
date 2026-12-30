# 场景、缸型与资产约定

改场景、加缸型、加资产前先看这页。运行和检查命令见 [README](README.md)。注释与文档用中文，沿用现有紧凑写法，换行用 LF。

## 单位与坐标

1 单位 = 0.26 m（`dims.js`）。缸内壁 x ±2.265、z ±0.865，水面 y = 1.84，+z 朝前玻璃。室内 9 缸共用同一缸体尺寸。

## 扫描资产格式

`public/assets/models/<name>/`：`<name>.gltf + .bin`（节点变换已烘进顶点，单位米，底面 y = 0，POSITION / NORMAL / TEXCOORD_0），可选 `<name>_lod.gltf`（镜像与体素用，≤ 9000 面）。贴图：

| 文件 | 通道 |
| --- | --- |
| `alb.jpg`（叶片为 `alb.webp`，A = 轮廓） | 去光反照率，sRGB。有效 UV 内线性亮度落在 0.02 至 0.80 |
| `nor.jpg` | 切线法线，OpenGL（+Y 向上），4:4:4 |
| `orm.jpg` | R = AO，G = 粗糙度，B = cavity（硬景）或 thickness（叶片、珊瑚肉质） |
| `hgt.jpg` | 高度，灰度。**硬景也要有** |

来源与授权写进各自的清单，只用 CC0 或已逐件核实可再分发的资产。原件放 `.assets-src/`，两处都不入 Git，所以必须能由脚本重新生成。

## 材质接口

`gMaterial({ albedo, alpha, normal, rough, ao, cavity, trans, metal, sway, position, prevPosition, twoSided })`，全是 TSL 节点，见 `gbuffer.js`。扫描三件套用 `scanned(asset)`。不许给非光源物件自发光。

## 场景与物件

- 场景 = `src/scenes/<id>.js` 的纯数据，格式见 `src/scenes/schema.js`，登记在 `scenes/index.js`，按需加载。页面参数 `?scene=<id>`。场景自己的机位写在 `tools/cams/<id>.json`，同名的盖掉 `tools/cams.json` 里的公共机位。
- 资产按目录名引用。`plant_ / moss_ / wood_ / coral_ / coral_rock_ / prop_ / stone_` 前缀自动归类，需要特别着色时在 `library.js` 的 `ASSETS` 登记；水草物种在 `SPECIES`。
- 缸型 = `src/shells/<kind>.js`，导出 `surfaces`（平铺材质名）与 `build(kit)`，件库在 `shells/kit.js`。
- 构建次序：底床 → 硬景 → 占位图 → 苔藓 → 水草 → 背膜（`aquascape.js`）。
- 成片的实例一律用 `batch.js` 的 `batch(几何变体, 实例表, 材质, 逐实例属性, 矩阵)`：同材质的变体合成一个绘制体，每个变体（可带粗细几档）是一段，按折射像单独剔除。不要一个变体建一个 InstancedMesh，瓶颈在 CPU 逐物件的开销。
- 每张折射像只在它占的屏幕矩形里剔除与光栅化（`optics.js` 的 `imageRects`，裁剪框由 `batch.js` 设到 pass 上）。改镜像判定时 JS 的 `mirrorsAt` 要与 WGSL 的 `keepN` 同步改。
- 苔藓：`moss:[{ a:'moss_tuft', on:['main'], n, s, tint }]`，按宿主资产自带的撒布点（沉木 `*_moss.json`、苔石 `*_anchors.json`）贴上去，随宿主移动。
- 水草高度归一后合批，`plants` 行里的高度就是成株高（单位 0.26 m）；有减面版的镜像里自动用减面版。
- 加载资产只走 `assets.js`（由 `main.js` 按 `sceneAssets(def)`、缸型 `surfaces`、`ROOM_SURFACES` 调用），不要在别处另写加载器：验收缓存按这份名单判断改一件资产要重测哪几缸。
- 性能工具遇到环境不安静会直接退出，不要加 `--allow-dirty-env` 凑结论。`tools/waivers.json` 里的豁免每条都要有依据和可核验的边界，见[已登记的豁免](../docs/reference/waivers.md)。
- 验收用 `tools/check.py`，它对着自动打的快照测。别对着开发服务器测：别人一改源码，测到的就是混合状态。
- 编辑一律走 `__dt.world.edit(id, patch, { live })`，它负责更新折射代理、静态阴影、体素 GI、避障和时域历史。
- 石材的可选外观写在场景的 `styles`：`tint`；`moss / mossTint / mossUV` 铺苔毯底层；`lite:true` 直视也用减面版（碎石）。
- `plants` 行第 7 项是色调 `[r,g,b]`，同一物种分深浅用它，不必加物种。`moss` 条目用 `spread` 让绒簇运行时撒布，宿主是多件合一的资产时按 `piece` 过滤锚点。
- `bed.grain.shape:'chip'` = 扁碎片（珊瑚砂），`bed.grain.stray` = 白砂里深色杂粒的比例。侧玻璃根部由 `bed.js` 自动补粒，草毯的 `side` 允许一半叶子压在玻璃上。
- 灯面分段写在 `shells/panels.js`，水面反射、波光与焦散共用；背光屏（`backdrop.kind:'screen'`）参与 GI。
- 认家的鱼（`fish/world.js` 的 `HOME_FISH`）守着 `tank.hosts()` 给的海葵位置。
- 水草落位一变，`tools/vein.py` 的主脉描点就要按新的底色图重描（只看 BaseColor，不许看亮度）。
- 会动的物件放 `DYN_LAYER`，并给 `prevPosition`。

## 加新缸时逐条自查

- 草不穿石穿木，不伸出玻璃；石脚、木脚埋进底床，没有悬空和插片感；鱼不卡在物件里。
- 同种石木重复使用时，朝向、倍率、倾角都错开，看不出是同一件。
- 茎草成丛种、留暗缝，不要排成整齐的墙；前景矮、后景高；大小对比明确，有一个主角。
- 白砂与高光不死白，暗部不死黑；亮度、色温像真实室内照片，颜色不过饱和。
- 水下仰视与 45° 斜视也要看：倒影、侧玻璃、背景里没有破洞、直线硬切和灰块。缸型的框柱宽度与颜色要写进场景的 `edge`，水里往外看才对得上。
- 柜体木纹顺着长边走，玻璃切边、硅胶、五金有真实厚度；灯具与缸沿真的接触，柜子落地。
- 不给非光源物件自发光，不用贴片假造光影。
- 绘制量以经典混养为参照：约 270 株茎草与阔叶、172 块地毯、5900 株针叶草、420 簇苔藓、7.3 万颗底床颗粒，在 4K 下已用到 9.5 ms（上限 10 ms）。`bed.grain.n` 已是共用的大头，不要再加。

- 碎石整圈贴地，坡上的要埋深，不能只有一个尖角触地；草毯别种在碎石堆上。
- 无框超白缸（rimless / ada）：玻璃切口透出低铁玻璃的淡青绿，硅胶缝细而半透明，从 `kit.glassEdges` 起步，近看要有真实厚度与微倒角。

资产的原大、建议倍率和摆法见[石材与器物](scripts/stones/README.md)、[珊瑚](scripts/corals/README.md)、[沉木与苔藓](scripts/wood/README.md)。水草物种名见 `library.js` 的 `SPECIES`。
