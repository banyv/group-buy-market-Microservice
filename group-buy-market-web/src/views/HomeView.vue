<template>
  <main class="product-page">
    <section class="product-gallery">
      <div class="gallery-track" :style="{ transform: `translateX(-${currentSlide * 100}%)` }">
        <img v-for="image in productImages" :key="image" :src="image" alt="商品图" />
      </div>
      <div class="gallery-dots">
        <button
          v-for="(_, index) in productImages"
          :key="index"
          :class="{ active: index === currentSlide }"
          type="button"
          :aria-label="`查看第 ${index + 1} 张商品图`"
          @click="currentSlide = index"
        />
      </div>
    </section>

    <section class="product-summary">
      <div>
        <h1>手写 MyBatis：渐进式源码实践（全彩）</h1>
        <div class="promotion-row">
          <span class="promotion-tag">大促优惠</span>
          <span>{{ promotionText }}</span>
        </div>
      </div>
      <div class="summary-actions">
        <button class="text-btn ops-entry-btn" type="button" @click="router.push('/ops')">运维诊断</button>
        <button class="text-btn" type="button" @click="router.push('/orders')">我的订单</button>
      </div>
    </section>

    <AppNotice :message="marketStore.error || pageError" type="error" />

    <section class="team-panel">
      <header>
        <h2>拼团队伍</h2>
        <span v-if="marketStore.config">
          {{ marketStore.config.teamStatistic.allTeamCount }} 队进行中
        </span>
      </header>

      <div v-if="marketStore.loading" class="empty-state">正在加载团购信息</div>
      <div v-else-if="!teams.length" class="empty-state">暂无可参与队伍，立即开团更快成团</div>

      <article v-for="team in teams" :key="team.teamId" class="team-card">
        <div>
          <strong>{{ obfuscateUserId(team.userId) }}</strong>
          <p>
            仅剩 {{ Math.max(0, team.targetCount - team.lockCount) }} 人，
            <CountdownText class="countdown" :value="team.validTimeCountdown" />
          </p>
        </div>
        <button class="group-join-btn" type="button" :disabled="paying" @click="handleGroupPay(team.teamId)">
          参与拼团
        </button>
      </article>
    </section>

    <div class="page-spacer" />

    <footer class="action-bar" v-if="goods">
      <button class="buy-alone-btn" type="button" :disabled="paying" @click="handleBuyAlone">
        单独购买 ￥{{ formatIntegerAmount(goods.originalPrice) }}
      </button>
      <button class="group-buy-btn" type="button" :disabled="paying" @click="handleGroupPay(null)">
        开团购买 ￥{{ formatIntegerAmount(goods.payPrice) }}
      </button>
    </footer>

    <PaymentConfirmModal
      v-if="paymentModal.visible"
      :amount="paymentModal.amount"
      @confirm="confirmPayment"
      @cancel="cancelPayment"
    />
  </main>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { createPayOrder } from '@/api/mall'
import { readApiError } from '@/api/http'
import AppNotice from '@/components/AppNotice.vue'
import CountdownText from '@/components/CountdownText.vue'
import PaymentConfirmModal from '@/components/PaymentConfirmModal.vue'
import { useAuthStore } from '@/stores/auth'
import { useMarketStore } from '@/stores/market'
import { formatIntegerAmount, obfuscateUserId } from '@/utils/format'
import {
  clearInsertedAlipayForm,
  extractPayAmount,
  insertAlipayForm,
  submitInsertedAlipayForm,
} from '@/utils/payment'

const router = useRouter()
const authStore = useAuthStore()
const marketStore = useMarketStore()

const productImages = [
  '/images/sku-13811216-01.png',
  '/images/sku-13811216-02.png',
  '/images/sku-13811216-03.png',
]
const currentSlide = ref(0)
const paying = ref(false)
const pageError = ref('')
const paymentModal = reactive({
  visible: false,
  amount: '0.00',
})
let sliderTimer: number | undefined

const goods = computed(() => marketStore.config?.goods ?? null)
const teams = computed(() => marketStore.config?.teamList ?? [])
const promotionText = computed(() => {
  const config = marketStore.config
  if (!config) return '加载中'
  return `直降 ￥${formatIntegerAmount(config.goods.deductionPrice)}，${config.teamStatistic.allTeamUserCount} 人正在抢`
})

onMounted(async () => {
  sliderTimer = window.setInterval(() => {
    currentSlide.value = (currentSlide.value + 1) % productImages.length
  }, 3000)

  if (authStore.userId) {
    await marketStore.loadMarketConfig(authStore.userId)
  }
})

onBeforeUnmount(() => {
  if (sliderTimer !== undefined) window.clearInterval(sliderTimer)
  clearInsertedAlipayForm()
})

async function handleBuyAlone() {
  if (!authStore.userId || !goods.value) return
  await submitPayOrder({
    productId: goods.value.goodsId,
    marketType: 0,
    fallbackPrice: goods.value.originalPrice,
  })
}

async function handleGroupPay(teamId: string | null) {
  if (!authStore.userId || !goods.value || !marketStore.config) return
  await submitPayOrder({
    productId: goods.value.goodsId,
    teamId,
    activityId: marketStore.config.activityId,
    marketType: 1,
    fallbackPrice: goods.value.payPrice,
  })
}

async function submitPayOrder(params: {
  productId: string
  teamId?: string | null
  activityId?: number
  marketType: number
  fallbackPrice: number
}) {
  if (!authStore.userId || paying.value) return

  paying.value = true
  pageError.value = ''

  try {
    const payFormHtml = await createPayOrder({
      userId: authStore.userId,
      productId: params.productId,
      teamId: params.teamId,
      activityId: params.activityId,
      marketType: params.marketType,
    })

    insertAlipayForm(payFormHtml)
    paymentModal.amount = extractPayAmount(payFormHtml, params.fallbackPrice)
    paymentModal.visible = true
  } catch (error) {
    pageError.value = readApiError(error, '创建支付订单失败')
  } finally {
    paying.value = false
  }
}

function confirmPayment() {
  const submitted = submitInsertedAlipayForm()
  if (!submitted) {
    pageError.value = '支付表单不存在，请重新下单'
  }
  paymentModal.visible = false
}

function cancelPayment() {
  paymentModal.visible = false
  clearInsertedAlipayForm()
}
</script>

<style scoped>
.summary-actions {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
}

.ops-entry-btn {
  background: #20272d;
  color: #fff;
}

@media (max-width: 560px) {
  .summary-actions {
    width: 100%;
  }

  .summary-actions button {
    flex: 1;
  }
}
</style>
