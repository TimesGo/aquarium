# 开发约定

给在这个仓库里写代码的人和编程代理看。注释和文档用中文。本机若有 `private/AGENTS.md`（已忽略，不入库），也照它做。

## 动手前

- 先看 `git status --short --branch`，保留别人还没提交的改动。
- 素材和本机产物不在 Git 里：`desktop/public/assets/`、`desktop/.assets-src/`、`.tmp/`、`private/`。不要运行 `git clean`、`git reset --hard`、`git checkout -- <路径>`、`git restore`、`git stash drop`，清掉就找不回来。要撤销自己的改动，按文件改回。
- 行为调整、目录搬动、画面升级分开改，出了回归才知道是谁引起的。
- 只改这次要改的范围，范围外的问题另提。

## 去哪里看

- [架构和改代码前要知道的事](docs/architecture.md) · [场景、缸型与资产约定](desktop/CONTRACTS.md)
- [运行、目录结构、开发与验收流程](desktop/README.md) · [鱼模的做法与重建](desktop/scripts/fish/README.md)
- [工具链、CI 与测试分组](docs/reference/toolchain-tests.md) · [视觉故障速查](docs/reference/visual-faults.md) · [豁免依据](docs/reference/waivers.md)

代码改动让文档过时时，同一次改动里更新对应页。

## 命令

```bash
npm run dev       # http://127.0.0.1:5195/ ，需要先准备好素材
npm run lint      # ESLint，只查正确性
npm run typecheck # 查 desktop/src/core 和首行写了 // @ts-check 的文件
npm test          # Vitest，tests/**/*.test.js
npx vitest run tests/core-habits.test.js -t "名称"   # 一个文件里的一条
npm run build     # 构建到 desktop/dist
npm run check     # 以上四项全跑
npm --prefix desktop run smoke                    # 一分钟内看光学
npm --prefix desktop run smoke -- clown --turn    # 看一种鱼
npm --prefix desktop run smoke -- --scene reef    # 看一口缸
```

提交钩子依次跑 lint、类型检查、测试，不要用 `--no-verify` 跳过。PowerShell 下写 `npm.cmd`。

## 写代码

- 不用格式化工具，代码刻意写得紧凑，不要整文件重排。
- `desktop/src/core/*.js` 第一行写 `// @ts-check`，写在 import 后面会漏检。
- JSDoc 参数写成 `f(/** @type {X} */ x)`。`[x=默认值]` 用在普通参数上会被当成解构。
- `@types/three` 要和 three 同版本。
- 单元测试只测纯逻辑。浏览器全局在 `beforeEach` 里用 `vi.stubGlobal` 顶替，需要真画布或显卡的模块不进单元测试。

## 验证

- 修缺陷先复现，再跑针对性的测试。改动途中只跑受影响的部分，定稿再跑全量。
- 画面改动要亲眼看同机位、同画质、同光照的改前改后图。抖动、穿插、拖尾看连续帧，单张图不算数。命令返回 0 只说明没有技术故障。
- 在浏览器里调试用 `window.__dt`（`desktop/src/debug.js`）：`step(n)` 走固定步，`clock.hold` 停住时间，`view(...)` 看几何缓冲，`inspectPixel(x, y)` 说出像素下是什么。`desktop/tools/` 已经包好了常用的，写新脚本前先找一找。
- 测试用临时存档目录，不碰用户的真实存档。
- 测性能前确认机器空闲、没有限频，测试时解除固定步长。
- 不为了通过去放宽阈值，也不随手加 `desktop/tools/waivers.json` 的豁免。
