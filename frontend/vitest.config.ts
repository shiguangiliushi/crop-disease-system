import { fileURLToPath } from 'node:url'
import { mergeConfig, defineConfig, configDefaults } from 'vitest/config'
import viteConfig from './vite.config'

export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environment: 'jsdom',
      // 第 109 批：去掉了原来那条 `src/_deprecated/**` —— 那个目录已删除
      // （删除前先建了版本控制，需要找回时 `git show 1f54f00:frontend/src/_deprecated/...`）。
      // 留一条指向不存在目录的排除规则，只会让后来的人去找它。
      exclude: [...configDefaults.exclude, 'e2e/**'],
      // element-plus 的 ESM 会从 CJS 的 @popperjs/core 里取具名导出，
      // 未经 Vite 处理时 vitest 会报 "Named export 'placements' not found"。
      // 让这两个包走 Vite 的转换管线（第 573 批：挂载测试要用真实组件）。
      server: {
        deps: {
          inline: ['element-plus', '@popperjs/core'],
        },
      },
      root: fileURLToPath(new URL('./', import.meta.url)),
    },
  }),
)
