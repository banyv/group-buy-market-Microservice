<template>
  <main class="login-page">
    <section class="login-panel">
      <img class="login-logo" src="/images/logo.png" alt="S Pay Mall" />
      <h1>欢迎登录</h1>

      <div class="qr-frame">
        <img class="qr-image" :class="{ pulse: loadingQr }" :src="qrImageUrl" alt="微信登录二维码" />
      </div>

      <p class="login-status">{{ statusText }}</p>

      <button class="primary-btn full-width" type="button" :disabled="loadingVisitor" @click="stealthLogin">
        {{ loadingVisitor ? '正在识别浏览器' : '无感登录' }}
      </button>

      <AppNotice :message="error" type="error" />
    </section>
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { checkLoginScene, weixinQrCodeTicketScene } from '@/api/mall'
import { readApiError } from '@/api/http'
import AppNotice from '@/components/AppNotice.vue'
import { useAuthStore } from '@/stores/auth'
import { getVisitorId } from '@/utils/fingerprint'

const router = useRouter()
const route = useRoute()
const authStore = useAuthStore()

const visitorId = ref('')
const ticket = ref('')
const error = ref('')
const loadingQr = ref(true)
const loadingVisitor = ref(false)
let pollingTimer: number | undefined

const qrImageUrl = computed(() =>
  ticket.value
    ? `https://mp.weixin.qq.com/cgi-bin/showqrcode?ticket=${encodeURIComponent(ticket.value)}`
    : '/images/placeholder.png',
)
const statusText = computed(() => (ticket.value ? '微信扫码后自动进入商城' : '正在生成登录二维码'))

onMounted(async () => {
  await initLogin()
})

onBeforeUnmount(() => {
  if (pollingTimer !== undefined) {
    window.clearInterval(pollingTimer)
  }
})

async function initLogin() {
  error.value = ''
  loadingQr.value = true

  try {
    visitorId.value = (await getVisitorId()).toUpperCase()
    ticket.value = await weixinQrCodeTicketScene(visitorId.value)
    loadingQr.value = false
    startPolling()
  } catch (err) {
    loadingQr.value = false
    error.value = readApiError(err, '登录二维码生成失败')
  }
}

function startPolling() {
  pollingTimer = window.setInterval(async () => {
    try {
      const token = await checkLoginScene(ticket.value, visitorId.value)
      if (token) {
        completeLogin(token)
      }
    } catch (err) {
      error.value = readApiError(err, '登录状态检查失败')
    }
  }, 3000)
}

async function stealthLogin() {
  loadingVisitor.value = true
  error.value = ''

  try {
    const token = visitorId.value || (await getVisitorId())
    completeLogin(token)
  } catch (err) {
    error.value = readApiError(err, '无感登录失败')
  } finally {
    loadingVisitor.value = false
  }
}

function completeLogin(token: string) {
  if (pollingTimer !== undefined) {
    window.clearInterval(pollingTimer)
  }
  authStore.setLoginToken(token)
  const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
  router.replace(redirect)
}
</script>
