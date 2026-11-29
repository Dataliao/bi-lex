/**
 * 「复制」这一件事的完整行为：写剪贴板 → 提示已复制 → 1.5 秒后复原。
 *
 * 抽出来的原因很实在：SQL 面板、Prompt 面板、历史抽屉三处都要这个交互，
 * 复制三遍就意味着三份"忘记清定时器/忘记复位"的机会。
 */

import { onBeforeUnmount, ref } from 'vue'

import { copyText } from '@/shared/utils/format'

const RESET_DELAY_MS = 1500

export function useCopy(source: () => string) {
  const copied = ref(false)
  const failed = ref(false)
  let timer: ReturnType<typeof setTimeout> | null = null

  function reset(): void {
    if (timer !== null) clearTimeout(timer)
    timer = setTimeout(() => {
      copied.value = false
      failed.value = false
      timer = null
    }, RESET_DELAY_MS)
  }

  async function copy(): Promise<boolean> {
    const ok = await copyText(source())
    copied.value = ok
    failed.value = !ok
    reset()
    return ok
  }

  onBeforeUnmount(() => {
    if (timer !== null) clearTimeout(timer)
  })

  return { copied, failed, copy }
}
