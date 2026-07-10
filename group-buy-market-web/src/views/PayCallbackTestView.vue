<template>
  <main class="callback-page">
    <section class="callback-panel">
      <header>
        <button class="back-btn" type="button" @click="router.push('/')">返回首页</button>
        <h1>支付回查测试</h1>
        <p>输入商户订单号，主动查询支付宝交易状态并更新本地订单。</p>
      </header>

      <form class="callback-form" @submit.prevent="runCallbackTest">
        <label for="outTradeNo">Out Trade No</label>
        <input
          id="outTradeNo"
          v-model.trim="outTradeNo"
          autocomplete="off"
          placeholder="例如：571486993823"
        />
        <button class="primary-btn full-width" type="submit" :disabled="loading">
          {{ loading ? '处理中...' : 'Run Callback Test' }}
        </button>
      </form>

      <section v-if="resultText" :class="['callback-result', resultSuccess ? 'success' : 'error']">
        <h2>Result</h2>
        <pre>{{ resultText }}</pre>
      </section>

      <section class="usage-panel">
        <h2>Usage</h2>
        <p>输入有效 outTradeNo 后执行回查；后端会调用支付宝查询接口，交易成功时同步更新订单状态。</p>
      </section>
    </section>
  </main>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { activePayNotify } from '@/api/mall'
import { readApiError } from '@/api/http'

const router = useRouter()
const outTradeNo = ref('')
const loading = ref(false)
const resultText = ref('')
const resultSuccess = ref(false)

async function runCallbackTest() {
  if (outTradeNo.value.length < 6) {
    resultSuccess.value = false
    resultText.value = 'Invalid outTradeNo'
    return
  }

  loading.value = true
  resultText.value = ''

  try {
    const data = await activePayNotify(outTradeNo.value)
    resultSuccess.value = true
    resultText.value = `Test success\n\ncode: 0000\ninfo: 调用成功\ndata: ${data}`
  } catch (error) {
    resultSuccess.value = false
    resultText.value = `Test failed\n\n${readApiError(error, 'Request failed')}`
  } finally {
    loading.value = false
  }
}
</script>
