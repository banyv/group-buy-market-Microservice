/// <reference types="vite/client" />

declare module '*.vue' {
  import type { DefineComponent } from 'vue'

  const component: DefineComponent<object, object, unknown>
  export default component
}

interface ImportMetaEnv {
  readonly VITE_MALL_API_BASE: string
  readonly VITE_MARKET_API_BASE: string
  readonly VITE_GOODS_ID: string
  readonly VITE_SOURCE: string
  readonly VITE_CHANNEL: string
  readonly VITE_AGENT_CONSOLE_URL?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
