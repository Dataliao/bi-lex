/**
 * 复制到剪贴板。
 *
 * 为什么单独抽出来：`navigator.clipboard` 只在 https / localhost 可用，
 * 内网 http 部署时它直接抛异常。退回到 textarea + execCommand 是唯一稳妥的路子，
 * 而这个兜底如果每个组件各写一遍，迟早有一处忘了写、点了没反应。
 */
export async function copyText(text: string): Promise<boolean> {
  if (!text) return false
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    try {
      const area = document.createElement('textarea')
      area.value = text
      area.setAttribute('readonly', '')
      area.style.position = 'fixed'
      area.style.opacity = '0'
      document.body.appendChild(area)
      area.select()
      const ok = document.execCommand('copy')
      area.remove()
      return ok
    } catch {
      return false
    }
  }
}

/** token 用量统一按三位分节展示，避免 12345 与 12,345 两种写法混在一起。 */
export function formatTokens(input: number | null, output: number | null): string {
  const total = (input ?? 0) + (output ?? 0)
  if (total <= 0) return '—'
  return total.toLocaleString()
}

/** 毫秒按量级换单位：短请求看毫秒，长请求看秒，否则数字位数让人读不出快慢。 */
export function formatLatency(ms: number | null): string {
  if (ms === null) return '—'
  if (ms < 1000) return `${ms} ms`
  return `${(ms / 1000).toFixed(1)} s`
}
