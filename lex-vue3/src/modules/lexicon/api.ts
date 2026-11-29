/** 词典接口：状态查询 + 同步构建。 */

import { http, request, TIMEOUT } from '@/shared/api/http'
import type { LexiconBuildResult, LexiconStatus } from '@/shared/api/types'

export const api = {
  status: () => request<LexiconStatus>(() => http.get<LexiconStatus>('/api/lexicon/status')),

  /**
   * 构建词典（同步）。
   *
   * `promote` 决定候选是否直接放行 —— 那是**开发期直通**，
   * 生产环境必须传 false，放行走人工审核（变更集 + 回放 + 签署）。
   */
  build: (promote: boolean) =>
    request<LexiconBuildResult>(() =>
      http.post<LexiconBuildResult>('/api/lexicon/build', { promote }, { timeout: TIMEOUT.build }),
    ),
}
