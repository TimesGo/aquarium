import { defineConfig } from 'vitest/config';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// 有些安全软件会拦第三方进程删 %TEMP% 里刚写入的大文件，所以 Windows 下把 TMP/TEMP 重定向到项目内的 .tmp/，测试起的子进程也跟着用
if (process.platform === 'win32') {
  const tmp = path.join(path.dirname(fileURLToPath(import.meta.url)), '.tmp');
  fs.mkdirSync(tmp, { recursive: true });
  process.env.TMP = tmp;
  process.env.TEMP = tmp;
}

export default defineConfig({
  test: {
    environment: 'node',           // 只测纯逻辑模块；浏览器全局按需在用例里 stub
    include: ['tests/**/*.test.js'],
    testTimeout: 30000, // 几何类用例不考察速度，默认 5 秒会误判超时
    expect: { requireAssertions: true }, // 防止条件或空循环让整条用例无断言通过
    restoreMocks: true,
    unstubGlobals: true,
  },
});
