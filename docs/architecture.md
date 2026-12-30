# 架构

Three.js WebGPU + TSL、原生 ES 模块、Vite、原生 DOM 界面、Electron 外壳。不用界面框架，不用 TypeScript，核心逻辑靠 JSDoc 做类型检查。

- `desktop/src/main.js` 负责组装，依赖以参数传入，不共享可变的全局状态。
- `desktop/src/core/` 是纯逻辑：鱼群模拟、习性、转向、缸壁边界、溶氧、随机数。能在 Node 里直接跑，不碰网格、材质和显卡，不引用外层模块。其余模块可以引用它，反过来不行。
- 场景是纯数据，在 `desktop/src/scenes/`。缸型在 `desktop/src/shells/`。格式和约定见 [CONTRACTS.md](../desktop/CONTRACTS.md)。
- 各文件的职责见 [desktop/README.md](../desktop/README.md#结构)。

## 一帧怎么画

1. 鱼群模拟走一步，更新实例姿态、灯和水面波谱。
2. 几何缓冲：水下的东西按平板折射搬到人眼看到的位置，每个入射面和镜像面各成一张像，一个 pass 画完。
3. 光照：灯影、透射、焦散。体素场和辐照度探针给出多次反弹的间接光。
4. 屏幕空间间接光、体积光，合成水和玻璃界面。
5. 时间抗锯齿、景深、AgX 调色，最后画液态玻璃界面。

流畅模式另走一条路：背景用较少的采样分帧重建，游鱼和饵料在单独一层按全分辨率画。

## 改代码前要知道的

- 鱼的行为只在 `core/fish-sim.js` 和 `src/fish/`。影响全缸的行为加成每帧 `ctx` 里的一个字段，不去引用界面或存档。
- 不要采样正在写的渲染目标。任何 NaN / Inf 像素都会被泛光和时间历史抹成黑块，可能小于 0 的数开方、求幂前先截住。
- 改画布尺寸后，重新分配的目标都要清一次；借用附件的画布要跟着缩放，否则 three 会沿用已销毁纹理的视图，画面全黑。
- 缸内物件要在 `createImages` 之前加进 `tank.group`，否则只有影子。静物挪动后调用 `lamps.invalidate()`。
- `pipe.render` 新增跨帧状态，要在 `debug.js` 的 `reset()` 里一起退回。
- WebGPU 一次绘制最多 8 个顶点缓冲，逐实例数据并进交错缓冲。
- 场景 id、物件 id 和 `store.js` 里的存储键不能改，用户的存档靠它们。

其他症状和原因见[视觉故障速查](reference/visual-faults.md)。
