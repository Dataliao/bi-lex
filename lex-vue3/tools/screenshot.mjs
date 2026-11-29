/**
 * 确认材料用的截图脚本。
 *
 * 用本机已装的 Chrome（playwright-core 不下载浏览器），跑一遍真实交互：
 * 输入问题 → 跑一次 → 截测试台 → 三档响应式 → 404。
 *
 * 用法：node tools/screenshot.mjs ["问题文本"] [--no-run]
 *   `--no-run` 只截静态页面，不真实调用模型（省 token）。
 */
import { chromium } from 'playwright-core'

const CHROME = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const BASE = process.env.SHOT_BASE ?? 'http://127.0.0.1:5173'
const QUESTION = process.argv[2] ?? '近 30 天已付款订单的金额合计'
const NO_RUN = process.argv.includes('--no-run')
const OUT = '../docs/reviews'
const STAMP = new Date().toISOString().slice(0, 10).replace(/-/g, '')

const browser = await chromium.launch({ executablePath: CHROME, headless: true })

async function shot(page, name, fullPage = false) {
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage })
  console.log('saved', name)
}

// ---------- 1440：idle ----------
const desktop = await browser.newContext({ viewport: { width: 1440, height: 900 } })
const page = await desktop.newPage()

page.on('console', (msg) => {
  if (msg.type() === 'error') console.log('[console error]', msg.text())
})

await page.goto(BASE, { waitUntil: 'networkidle' })
await page.waitForTimeout(800)
await shot(page, `page-testbench-idle-1440-${STAMP}`)

if (!NO_RUN) {
  await page.getByRole('textbox').first().fill(QUESTION)
  await page.waitForTimeout(200)
  await page.getByRole('button', { name: '跑一次' }).click()

  // 等待结果落地：链路条出现"执行"这一步的数据，或错误卡片出现
  await page.waitForFunction(
    () => !document.body.innerText.includes('运行中'),
    { timeout: 180_000 },
  )
  await page.waitForTimeout(800)
  await shot(page, `page-testbench-result-1440-${STAMP}`)
  await shot(page, `page-testbench-result-full-1440-${STAMP}`, true)

  // 历史记录抽屉
  const firstHistory = page.locator('.hist__item').first()
  if ((await firstHistory.count()) > 0) {
    await firstHistory.click()
    await page.waitForTimeout(1200) // 等抽屉动画收尾，否则按钮会截在过渡帧上
    await shot(page, `page-testbench-history-1440-${STAMP}`)
    await page.keyboard.press('Escape')
    await page.waitForTimeout(400)
  }
}

// ---------- 768 / 375：同一次运行缩两种宽度 ----------
// 不重跑第二遍模型：结果状态就在当前页面里，改 viewport 就能看两种断点的真实排版。
// 空的页面截图看不出"面板会不会溢出"，那正是响应式要验证的东西。
await page.setViewportSize({ width: 768, height: 1024 })
await page.waitForTimeout(700)
await shot(page, `page-testbench-768-${STAMP}`)

await page.setViewportSize({ width: 375, height: 812 })
await page.waitForTimeout(700)
await shot(page, `page-testbench-375-${STAMP}`)

await page.setViewportSize({ width: 1440, height: 900 })

// ---------- 404 ----------
await page.goto(`${BASE}/no-such-page`, { waitUntil: 'networkidle' })
await page.waitForTimeout(400)
await shot(page, `page-notfound-1440-${STAMP}`)

await browser.close()
console.log('done')
