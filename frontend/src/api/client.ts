/**
 * HTTP 出口只有一个：本文件。
 *
 * 三条硬约束：
 * 1. 后端地址**不写死**——全部走相对路径，由 Vite 代理（开发）或同源静态托管（生产）转发。
 * 2. 超时分两档：诊断接口会真实调模型，普通接口不该陪着等 4 分钟。
 * 3. 错误必须变成**人话**再抛出去。axios 原始报错是 "Network Error"，
 *    运维看到这个词永远不知道是后端没启动还是 SQL 太慢。
 */

import axios, { AxiosError } from 'axios'

import type {
  Diagnosis,
  HealthPayload,
  LexiconBuildResult,
  LexiconStatus,
  TraceItem,
} from './types'

const NORMAL_TIMEOUT_MS = 30_000
const DIAGNOSE_TIMEOUT_MS = 240_000
/** 构建词典是同步接口：几百条约 1~3 秒，大库十几秒，给足余量但不至于无限等。 */
const BUILD_TIMEOUT_MS = 120_000

export class ApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const http = axios.create({ timeout: NORMAL_TIMEOUT_MS })

function toReadableError(error: unknown): ApiError {
  if (error instanceof AxiosError) {
    if (error.code === 'ECONNABORTED') {
      return new ApiError('请求超时。诊断会真实调用模型，单题 10~60 秒属正常，可稍后重试。')
    }
    if (error.response) {
      const data = error.response.data as { detail?: unknown } | undefined
      const detail = data?.detail
      const text =
        typeof detail === 'string'
          ? detail
          : Array.isArray(detail)
            ? detail.map((d) => (d as { msg?: string }).msg ?? '').join('；')
            : ''
      return new ApiError(text || `服务返回 ${error.response.status}`, error.response.status)
    }
    return new ApiError('连不上后端服务。确认 5055 端口已启动（uvicorn api.main:app）。')
  }
  if (error instanceof Error) return new ApiError(error.message)
  return new ApiError('未知错误')
}

async function request<T>(fn: () => Promise<{ data: T }>): Promise<T> {
  try {
    const response = await fn()
    return response.data
  } catch (error) {
    throw toReadableError(error)
  }
}

export interface DiagnosePayload {
  question: string
  use_vector?: boolean
}

export const api = {
  health: () => request<HealthPayload>(() => http.get<HealthPayload>('/healthz')),

  diagnose: (payload: DiagnosePayload) =>
    request<Diagnosis>(() =>
      http.post<Diagnosis>('/api/eval/diagnose', payload, { timeout: DIAGNOSE_TIMEOUT_MS }),
    ),

  /** `channels` 逗号分隔。默认排除 `test`（pytest 留痕），否则历史里全是测试噪音。 */
  traces: (params: { limit?: number; channels?: string } = {}) =>
    request<TraceItem[]>(() =>
      http.get<TraceItem[]>('/api/traces', {
        params: {
          limit: params.limit ?? 30,
          channels: params.channels ?? 'api,eval,replay,cli',
        },
      }),
    ),

  lexiconStatus: () => request<LexiconStatus>(() => http.get<LexiconStatus>('/api/lexicon/status')),

  /**
   * 构建词典（同步）。
   *
   * `promote` 决定候选是否直接放行 —— 那是**开发期直通**，
   * 生产环境必须传 false，放行走人工审核（变更集 + 回放 + 签署）。
   */
  lexiconBuild: (promote: boolean) =>
    request<LexiconBuildResult>(() =>
      http.post<LexiconBuildResult>(
        '/api/lexicon/build',
        { promote },
        { timeout: BUILD_TIMEOUT_MS },
      ),
    ),
}
