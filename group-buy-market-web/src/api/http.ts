import axios, {
  AxiosError,
  AxiosHeaders,
  type AxiosInstance,
  type InternalAxiosRequestConfig,
} from 'axios'
import type { ApiResponse } from '@/types/api'
import { deleteCookie, getCookie } from '@/utils/cookie'

export class ApiError extends Error {
  code: string
  response?: ApiResponse<unknown>

  constructor(message: string, code = 'ERROR', response?: ApiResponse<unknown>) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.response = response
  }
}

function createClient(baseURL: string): AxiosInstance {
  const client = axios.create({
    baseURL,
    timeout: 15000,
    headers: {
      'Content-Type': 'application/json',
    },
  })

  client.interceptors.request.use((config) => withLoginToken(config))

  client.interceptors.response.use(
    (response) => response,
    (error: AxiosError) => {
      const status = error.response?.status
      if (status === 401 || status === 403) {
        redirectToLogin()
      }

      const message = error.response
        ? `HTTP ${error.response.status}: ${error.response.statusText}`
        : error.message || '网络请求失败'
      return Promise.reject(new ApiError(message, status ? String(status) : 'ERROR'))
    },
  )

  return client
}

function withLoginToken(config: InternalAxiosRequestConfig): InternalAxiosRequestConfig {
  const token = getCookie('loginToken')
  if (!token) return config

  const headers = AxiosHeaders.from(config.headers)
  headers.set('Authorization', `Bearer ${token}`)
  headers.set('X-Login-Token', token)
  config.headers = headers

  return config
}

function redirectToLogin(): void {
  if (typeof window === 'undefined') return

  deleteCookie('loginToken')

  const currentPath = `${window.location.pathname}${window.location.search}${window.location.hash}`
  if (window.location.pathname === '/login') return

  window.location.assign(`/login?redirect=${encodeURIComponent(currentPath)}`)
}

export const mallHttp = createClient(import.meta.env.VITE_MALL_API_BASE)
export const marketHttp = createClient(import.meta.env.VITE_MARKET_API_BASE)

export function unwrapResponse<T>(response: ApiResponse<T>, fallbackMessage = '请求失败'): T {
  if (response.code === '0003') {
    redirectToLogin()
    throw new ApiError(response.info || '登录已失效，请重新登录', response.code, response as ApiResponse<unknown>)
  }

  if (response.code !== '0000') {
    throw new ApiError(response.info || fallbackMessage, response.code, response as ApiResponse<unknown>)
  }

  if (response.data === undefined || response.data === null) {
    throw new ApiError(response.info || '接口未返回数据', response.code, response as ApiResponse<unknown>)
  }

  return response.data
}

export function readApiError(error: unknown, fallback = '操作失败'): string {
  if (error instanceof ApiError) {
    return error.message || fallback
  }

  if (error instanceof Error) {
    return error.message || fallback
  }

  return fallback
}
