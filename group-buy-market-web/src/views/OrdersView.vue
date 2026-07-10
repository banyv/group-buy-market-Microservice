<template>
  <main class="orders-page">
    <header class="page-header">
      <button class="back-btn" type="button" @click="router.push('/')">返回首页</button>
      <div>
        <h1>我的订单</h1>
        <p>用户 ID：{{ obfuscateUserId(authStore.userId || '') }}</p>
      </div>
    </header>

    <AppNotice :message="notice.message" :type="notice.type" />

    <section class="orders-container">
      <div v-if="!orderStore.orders.length && !orderStore.loading" class="empty-state">
        暂无订单数据
      </div>

      <article v-for="order in orderStore.orders" :key="order.id" class="order-card">
        <header>
          <div>
            <span>订单号</span>
            <strong>{{ order.orderId }}</strong>
          </div>
          <em :class="['order-status', statusClass(order.status)]">{{ statusText(order.status) }}</em>
        </header>

        <div class="order-body">
          <h2>{{ order.productName || '测试商品' }}</h2>
          <div class="order-meta">
            <span>{{ formatDateTime(order.orderTime) }}</span>
            <strong>￥{{ formatAmount(order.payAmount || order.totalAmount) }}</strong>
          </div>
        </div>

        <footer>
          <button
            class="refund-btn"
            type="button"
            :disabled="refundDisabled(order.status)"
            @click="showRefundModal(order.orderId)"
          >
            {{ refundText(order.status) }}
          </button>
        </footer>
      </article>

      <button
        v-if="orderStore.hasMore"
        class="load-more-btn"
        type="button"
        :disabled="orderStore.loading"
        @click="loadMore"
      >
        {{ orderStore.loading ? '加载中...' : '加载更多' }}
      </button>
    </section>

    <div v-if="refundModal.visible" class="modal-backdrop" @click.self="hideRefundModal">
      <section class="confirm-dialog" role="dialog" aria-modal="true">
        <h2>确认退单</h2>
        <p>确定要申请退单吗？退单后订单状态会进入退款或关闭流程。</p>
        <div class="dialog-actions">
          <button class="secondary-btn" type="button" @click="hideRefundModal">取消</button>
          <button class="danger-btn" type="button" :disabled="refunding" @click="processRefund">
            {{ refunding ? '提交中...' : '确认退单' }}
          </button>
        </div>
      </section>
    </div>
  </main>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { refundOrder } from '@/api/mall'
import { readApiError } from '@/api/http'
import AppNotice from '@/components/AppNotice.vue'
import { useAuthStore } from '@/stores/auth'
import { useOrderStore } from '@/stores/orders'
import type { OrderStatus } from '@/types/api'
import { formatAmount, formatDateTime, obfuscateUserId, statusText } from '@/utils/format'

const router = useRouter()
const authStore = useAuthStore()
const orderStore = useOrderStore()
const refunding = ref(false)
const refundModal = reactive({
  visible: false,
  orderId: '',
})
const notice = reactive({
  message: '',
  type: 'info' as 'info' | 'success' | 'error',
})

onMounted(async () => {
  if (authStore.userId) {
    await orderStore.refresh(authStore.userId)
  }
})

async function loadMore() {
  if (!authStore.userId) return
  try {
    await orderStore.loadMore(authStore.userId)
  } catch (error) {
    showNotice(readApiError(error, '订单加载失败'), 'error')
  }
}

function showRefundModal(orderId: string) {
  refundModal.orderId = orderId
  refundModal.visible = true
}

function hideRefundModal() {
  refundModal.visible = false
  refundModal.orderId = ''
}

async function processRefund() {
  if (!authStore.userId || !refundModal.orderId) return

  refunding.value = true
  try {
    const result = await refundOrder({
      userId: authStore.userId,
      orderId: refundModal.orderId,
    })

    if (!result.success) {
      showNotice(result.message || '退单失败', 'error')
      return
    }

    showNotice('退单申请已提交', 'success')
    hideRefundModal()
    await orderStore.refresh(authStore.userId)
  } catch (error) {
    showNotice(readApiError(error, '退单失败'), 'error')
  } finally {
    refunding.value = false
  }
}

function refundDisabled(status: OrderStatus): boolean {
  return status === 'CLOSE' || status === 'WAIT_REFUND'
}

function refundText(status: OrderStatus): string {
  if (status === 'CLOSE') return '已关闭'
  if (status === 'WAIT_REFUND') return '退款中'
  return '申请退单'
}

function statusClass(status: OrderStatus): string {
  return `status-${String(status).toLowerCase().replace(/_/g, '-')}`
}

function showNotice(message: string, type: 'info' | 'success' | 'error') {
  notice.message = message
  notice.type = type
}
</script>
