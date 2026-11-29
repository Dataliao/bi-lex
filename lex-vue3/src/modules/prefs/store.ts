/**
 * 唯一的"偏好"Store：只存 UI 偏好，落 localStorage。
 *
 * 依赖方向：**只有别的 Store 读它，它不读任何 Store**。
 * 一旦反向依赖出现，Pinia 就会在初始化顺序上咬人（读到的还是初始值）。
 *
 * 不存任何凭据、不存查询内容 —— 浏览器存储是明文，只该放"无关紧要但懒得每次设"的东西。
 */

import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

const STORAGE_KEY = 'bi-lex.prefs.v1'

interface Prefs {
  /** 诊断时是否启用向量召回（关闭可对比"纯精确匹配"的效果） */
  useVector: boolean
}

const FALLBACK: Prefs = { useVector: true }

function readPrefs(): Prefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return FALLBACK
    const parsed = JSON.parse(raw) as Partial<Prefs>
    return {
      useVector: typeof parsed.useVector === 'boolean' ? parsed.useVector : FALLBACK.useVector,
    }
  } catch {
    return FALLBACK
  }
}

export const usePrefsStore = defineStore('prefs', () => {
  const useVector = ref(readPrefs().useVector)

  watch(useVector, () => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ useVector: useVector.value }))
  })

  return { useVector }
})
