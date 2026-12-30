# 参考：工具链、CI 与测试分组

> 测试分组或工具链变动时同步更新本页。

## 工具链与 CI

- [检查工作流](../../.github/workflows/check.yml) 在发往 main 的 PR、main 推送和手动运行时，依次执行 `npm ci`、lint、类型检查、`npm test` 和 `npm run build`，只检查，不发布。桌面素材不在 Git 里，缺素材的用例在 CI 上自动缩小范围。
- `.githooks/pre-commit` 在提交时跑 lint → 类型检查 → 测试。`npm install` 通过 `prepare` 脚本启用它。不用 `--no-verify` 跳过。
- `.nvmrc` 固定 24.12.0，`package.json` 的 `engines` 与 Vitest 的要求一致，由 `tests/toolchain.test.js` 核对。
- 故意不用格式化工具：代码是紧凑的着色器写法，不整仓重排。ESLint 只查正确性：未用变量、空 `catch`、`prefer-const`、`eqeqeq`。
- 类型检查覆盖 `desktop/src/core/*.js`。`checkJs` 是关的，每个文件靠**首行**的 `// @ts-check` 启用，写在 `import` 后面会被忽略，由 `tests/ts-check-header.test.js` 核对。`@types/three` 要和 three 同版本，否则会把 three 的源码拉进来查。参数写 `f(/** @type {X} */ x)`，普通默认参数不写 `[x=default]`。
- `tests/import-cycles.test.js` 禁止 `desktop/src/` 内的静态循环引用。
- `vitest.config.js` 把临时目录指到仓库内，避开系统临时目录的权限问题。

## 测试分组

Vitest 要求每个用例至少有一次断言，遇到空集合先核对适用范围。

- `core-*`：鱼群模拟、习性、转向、逗鱼、钻洞、缸壁边界、照片鱼步态和随机数。纯逻辑，不需要素材。
- `desktop-fish*`、`desktop-pursuit`、`desktop-pin`、`desktop-rewind`、`desktop-tempo`、`desktop-helm` 等：鱼的避障、追食、转身和编辑时的反应。`desktop-fish` 按合成硬景和距离场、实景扫描、编辑三个文件并行，共用[鱼群构造和独立碰撞裁判](../../tests/fixtures/fish-world.js)。硬景和钻拱默认各 1,200 步，扫描种子 1。移石时先让裁判检出超过 50 次穿模，再检查游出后的 600 步零穿模。
- 完整模式运行 `FISH_FULL=1 npm test -- tests/desktop-fish.test.js tests/desktop-fish-scan.test.js tests/desktop-fish-edit.test.js`，硬景和钻拱各 3,600 步，扫描种子 1 和 40，合成种子 3。没有扫描素材时只执行可用的场景。
- `desktop-{light,light-rig,photometry,optics,glass,images,render,realtime,plant-velocity}`、`resource-lifetime`：灯光、测光、折射和渲染管线里能在 Node 算的部分。
- `desktop-{scene,river,stream,lotus,outdoor,editor,plant-edit,load,play,follow}`：场景数据、自然水域、编辑器、加载和操作。
- `desktop-tools` 调用 `python -X utf8 -m unittest discover -s desktop/tools`。没装 Python 时跳过入口，缺 numpy、Pillow、playwright、OpenCV 时按组跳过，缺项目自己的模块仍报错。

浏览器全局对象（`localStorage`、`addEventListener`、`document`）在 `beforeEach` 里用 `vi.stubGlobal` 替换，Vitest 每个用例后会还原。three 的几何与材质可以在 Node 里构造，要真画布或显卡的模块不进单元测试。

全套约 30–50 秒，会占满 CPU，不要和性能采样、抗闪烁同时跑。

## 生产构建对照与异常测试

在仓库根目录运行。每个版本用一个新的空目录保存构建，保留旧版本以便复核。需要本机 Chrome、支持 WebGPU 的显卡、桌面素材和 Python 包 `playwright`、`psutil`、`numpy`、`Pillow`。

```powershell
$dest = '.tmp/experience-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
npm.cmd --prefix desktop run build -- --outDir "../$dest/desktop"
python -X utf8 desktop/tools/experience.py $dest shots
python -X utf8 desktop/tools/experience.py $dest exercise
python -X utf8 desktop/tools/experience.py $dest faults
python -X utf8 desktop/tools/experience.py $dest perf --runs 5
python -X utf8 desktop/tools/load.py "$dest/load" --build "$dest/desktop"
```

- `shots` 默认 1920×1080，拍主界面、换缸、灯光和编辑四张。固定机位、步长和取图时间，不用于性能结论。
- `exercise` 走真实页面，覆盖工具栏、键盘、五种窗口大小、200 次面板开合、换缸入口和帧率面板。`faults` 只向测试页注入“不支持 WebGPU”“素材缺失”“首帧报错”，核对提示、重试和渲染状态恢复。两者有断言失败或意外页面错误时返回非零。
- `perf` 独占显卡并检查环境，默认 3840×2160。每次新开一个浏览器配置，记录从导航到首帧 GPU 完成的时间，等 5.5 秒后在自然循环测 360 个提交间隔。吞吐量按 1000 除以平均间隔毫秒数计算，不能当作显示器实际刷新率。私有提交量把本次 Chrome 进程树各进程私有字节加总，取三次的中位数，独立显存另计。
- `load.py --build` 对指定的构建做两轮换缸，测真实界面选择到首帧 GPU 完成的时间，并核对场景 ID。省略 `--build` 时沿用源码快照。对照两版时，`load.json` 的 `indexSha256` 应与对应版本的启动记录一致。
- 每一批输出到独立带时间的目录，`run.json` 有环境信息，`1/sample.json` 等保留单次数据。只有 `perf` 批次的 `eligible` 为真时才用于对照，分别取两批的中位数。`profile` 用于解释耗时，开着采样器的读数不参与对照。`check.py perf` 仍负责多机位和鱼种特写门槛。
