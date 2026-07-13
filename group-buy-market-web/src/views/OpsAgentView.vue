<template>
  <main class="ops-page">
    <header class="ops-header">
      <button class="ops-button" type="button" @click="router.push('/')">返回商城</button>
      <div class="ops-title">
        <span>S PAY OPS</span>
        <h1>拼团交易诊断</h1>
      </div>
      <div class="ops-actions">
        <button class="ops-button" type="button" @click="reloadConsole">重新加载</button>
        <button
          class="ops-button ops-button-primary"
          type="button"
          :disabled="!agentUrlConfigured"
          title="生产环境需先配置 VITE_AGENT_CONSOLE_URL"
          @click="openStandalone"
        >
          新窗口打开
        </button>
      </div>
    </header>

    <section class="console-frame" aria-label="Agent 运维诊断工作台">
      <div v-if="loading" class="frame-state" aria-live="polite">
        <span class="loading-indicator" aria-hidden="true" />
        <strong>正在连接运维 Agent</strong>
      </div>
      <div v-else-if="loadFailed" class="frame-state frame-state-error" role="alert">
        <strong>Agent 工作台暂时无法访问</strong>
        <span>{{ failureDetail }}</span>
        <button v-if="agentUrlConfigured" class="ops-button" type="button" @click="reloadConsole">重新连接</button>
      </div>
      <iframe
        v-if="agentReady"
        :key="reloadKey"
        :src="embeddedUrl"
        title="S Pay 拼团交易诊断工作台"
        sandbox="allow-forms allow-same-origin allow-scripts"
        allow="clipboard-write"
        referrerpolicy="no-referrer"
        @load="handleLoad"
      />
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

const DEFAULT_AGENT_URL = 'http://127.0.0.1:8808/'
const LOAD_TIMEOUT_MS = 10000
const HEALTH_TIMEOUT_MS = 3000
const HEALTH_CHECK_INTERVAL_MS = 5000

const router = useRouter()
const reloadKey = ref(0)
const loading = ref(true)
const loadFailed = ref(false)
const agentReady = ref(false)
let loadTimer: number | undefined
let healthTimer: number | undefined
let healthCheckInFlight = false

const configuredAgentUrl = String(import.meta.env.VITE_AGENT_CONSOLE_URL || '').trim()
const agentUrlConfigured = computed(() => import.meta.env.DEV || Boolean(configuredAgentUrl))
const standaloneUrl = computed(() => normalizeAgentUrl(configuredAgentUrl))
const failureDetail = computed(() =>
  agentUrlConfigured.value
    ? standaloneUrl.value
    : '生产环境必须配置 VITE_AGENT_CONSOLE_URL，不能使用浏览器本机的 127.0.0.1:8808。',
)
const embeddedUrl = computed(() => {
  if (!standaloneUrl.value) return ''
  const url = new URL(standaloneUrl.value)
  url.searchParams.set('embed', '1')
  return url.toString()
})
const healthUrl = computed(() => {
  if (import.meta.env.DEV) return '/agent-health/health'
  if (!standaloneUrl.value) return ''
  return new URL('health', standaloneUrl.value).toString()
})

onMounted(() => {
  void connectAgent()
  healthTimer = window.setInterval(() => void refreshAgentHealth(), HEALTH_CHECK_INTERVAL_MS)
})

onBeforeUnmount(() => {
  clearLoadTimer()
  if (healthTimer !== undefined) window.clearInterval(healthTimer)
})

function normalizeAgentUrl(configuredUrl?: string) {
  if (!configuredUrl && !import.meta.env.DEV) return ''
  try {
    return new URL(configuredUrl || DEFAULT_AGENT_URL, window.location.origin).toString()
  } catch {
    return DEFAULT_AGENT_URL
  }
}

async function connectAgent() {
  loading.value = true
  loadFailed.value = false
  agentReady.value = false

  if (!(await requestAgentHealth())) {
    loading.value = false
    loadFailed.value = true
    return
  }

  reloadKey.value += 1
  agentReady.value = true
  startLoadTimer()
}

async function refreshAgentHealth() {
  if (healthCheckInFlight) return
  healthCheckInFlight = true
  try {
    const healthy = await requestAgentHealth()
    if (!healthy && agentReady.value) {
      clearLoadTimer()
      agentReady.value = false
      loading.value = false
      loadFailed.value = true
    } else if (healthy && !agentReady.value) {
      await connectAgent()
    }
  } finally {
    healthCheckInFlight = false
  }
}

async function requestAgentHealth() {
  if (!agentUrlConfigured.value || !healthUrl.value) return false
  const controller = new AbortController()
  const timeout = window.setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS)
  try {
    const response = await fetch(healthUrl.value, {
      cache: 'no-store',
      signal: controller.signal,
    })
    return response.ok
  } catch {
    return false
  } finally {
    window.clearTimeout(timeout)
  }
}

function startLoadTimer() {
  clearLoadTimer()
  loadTimer = window.setTimeout(() => {
    loading.value = false
    loadFailed.value = true
  }, LOAD_TIMEOUT_MS)
}

function clearLoadTimer() {
  if (loadTimer !== undefined) {
    window.clearTimeout(loadTimer)
    loadTimer = undefined
  }
}

function handleLoad() {
  clearLoadTimer()
  loading.value = false
  loadFailed.value = false
}

function reloadConsole() {
  void connectAgent()
}

function openStandalone() {
  if (!standaloneUrl.value) return
  window.open(standaloneUrl.value, '_blank', 'noopener,noreferrer')
}
</script>

<style scoped>
.ops-page {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  min-height: 100vh;
  background: #eef1f3;
}

.ops-header {
  z-index: 2;
  display: grid;
  grid-template-columns: minmax(110px, 1fr) auto minmax(110px, 1fr);
  align-items: center;
  gap: 18px;
  min-height: 70px;
  padding: 12px 18px;
  border-bottom: 1px solid #303840;
  background: #20272d;
  color: #fff;
}

.ops-title {
  text-align: center;
}

.ops-title span {
  display: block;
  margin-bottom: 3px;
  color: #ef8b66;
  font-family: Consolas, 'Courier New', monospace;
  font-size: 10px;
  font-weight: 800;
}

.ops-title h1 {
  margin: 0;
  font-size: 18px;
  letter-spacing: 0;
}

.ops-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.ops-button {
  min-height: 36px;
  border: 1px solid #59636c;
  border-radius: 6px;
  background: #2e373f;
  color: #fff;
  padding: 8px 13px;
  font-weight: 700;
}

.ops-header > .ops-button {
  justify-self: start;
}

.ops-button:hover {
  background: #3a454e;
}

.ops-button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.ops-button-primary {
  border-color: #e25320;
  background: #e25320;
}

.ops-button-primary:hover {
  background: #b93d14;
}

.console-frame {
  position: relative;
  min-height: 0;
  overflow: hidden;
}

.console-frame iframe {
  display: block;
  width: 100%;
  height: 100%;
  min-height: calc(100vh - 70px);
  border: 0;
  background: #fff;
}

.frame-state {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: grid;
  place-content: center;
  justify-items: center;
  gap: 12px;
  background: #eef1f3;
  color: #59636c;
}

.frame-state span {
  max-width: min(600px, calc(100vw - 40px));
  overflow-wrap: anywhere;
}

.frame-state-error {
  color: #8e252c;
}

.loading-indicator {
  width: 28px;
  height: 28px;
  border: 3px solid #cfd5da;
  border-top-color: #e25320;
  border-radius: 50%;
  animation: rotate 0.8s linear infinite;
}

@keyframes rotate {
  to {
    transform: rotate(360deg);
  }
}

@media (max-width: 700px) {
  .ops-header {
    grid-template-columns: 1fr auto;
  }

  .ops-title {
    grid-column: 1 / -1;
    grid-row: 1;
  }

  .ops-header > .ops-button,
  .ops-actions {
    grid-row: 2;
  }

  .ops-actions .ops-button:first-child {
    display: none;
  }

  .console-frame iframe {
    min-height: calc(100vh - 118px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .loading-indicator {
    animation: none;
  }
}
</style>
