/**
 * HTTP 出口只有一个：本文件。
 *
 * 三条硬约束：
 * 1. 后端地址**不写死**——全部走相对路径，由 Vite 代理（开发）或同源静态托管（生产）转发。
 * 2. 超时分三档：诊断会真实调模型，普通接口不该陪着等 4 分钟。
 * 3. 错误必须变成**人话**再抛出去。axios 原始报错是 "Network Error"，
 *    运维看到这个词永远不知道是后端没启动还是 SQL 太慢。
 *
 * 各功能模块只在自己的 `api.ts` 里写"调哪个路径、传什么参数"，
 * 连接、超时、错误翻译这些重复逻辑统一留在这里。
 */

import axios, { AxiosError } from 'axios'

export const TIMEOUT = {
  /** 普通读写接口 */
  normal: 30_000,
  /** 问答：一次 10~60 秒属正常 */
  diagnose: 240_000,
  /** 构建词典：同步接口，几百条约 1~3 秒，大库十几秒 */
  build: 120_000,
} as const

export class ApiError extends Error {
  readonly status: number | null

  constructor(message: string, status: number | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

const http = axios.create({ timeout: TIMEOUT.normal })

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

/** 统一入口：成功只回 data，失败一律抛 `ApiError`（提示语可直接上屏）。 */
export async function request<T>(fn: () => Promise<{ data: T }>): Promise<T> {
  try {
    const response = await fn()
    return response.data
  } catch (error) {
    throw toReadableError(error)
  }
}

export { http }
