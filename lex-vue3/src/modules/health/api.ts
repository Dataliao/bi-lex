/** 健康探针：唯一的接口是 `/healthz`。 */

import { http, request } from '@/shared/api/http'
import type { HealthPayload } from '@/shared/api/types'

export const api = {
  health: () => request<HealthPayload>(() => http.get<HealthPayload>('/healthz')),
}
