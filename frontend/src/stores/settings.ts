/**
 * 唯一的"偏好"Store。
 *
 * 依赖方向：**只有别的 Store 读它，它不读任何 Store**。
 * 一旦反向依赖出现，Pinia 就会在初始化顺序上咬人（读到的还是初始值）。
 *
 * 落 localStorage 的只有 UI 偏好 —— 不含任何凭据、不含查询内容。
 */

import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

const STORAGE_KEY = 'bi-lex.prefs.v1'

interface Prefs {
  useVector: boolean
  autoRunOnSelect: boolean
}

function readPrefs(): Prefs {
  const fallback: Prefs = { useVector: true, autoRunOnSelect: false }
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw) as Partial<Prefs>
    return {
      useVector: typeof parsed.useVector === 'boolean' ? parsed.useVector : fallback.useVector,
      autoRunOnSelect:
        typeof parsed.autoRunOnSelect === 'boolean'
          ? parsed.autoRunOnSelect
          : fallback.autoRunOnSelect,
    }
  } catch {
    return fallback
  }
}

export const useSettingsStore = defineStore('settings', () => {
  const initial = readPrefs()
  const useVector = ref(initial.useVector)
  const autoRunOnSelect = ref(initial.autoRunOnSelect)

  watch([useVector, autoRunOnSelect], () => {
    localStorage.setItem(
      STORAGE_KEY,
      JSON.stringify({ useVector: useVector.value, autoRunOnSelect: autoRunOnSelect.value }),
    )
  })

  return { useVector, autoRunOnSelect }
})
