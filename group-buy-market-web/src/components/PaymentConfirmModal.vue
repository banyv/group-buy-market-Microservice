<template>
  <div class="modal-backdrop" @click.self="$emit('cancel')">
    <section class="payment-dialog" aria-modal="true" role="dialog">
      <h2>支付确认</h2>
      <p class="payment-amount">支付金额：￥{{ amount }}</p>
      <div class="sandbox-account">
        <span>买家账号</span>
        <button type="button" @click="copyAccount">{{ buyerAccount }}</button>
      </div>
      <p class="payment-help">登录密码：111111　支付密码：111111</p>
      <div class="dialog-actions">
        <button class="secondary-btn" type="button" @click="$emit('cancel')">取消支付</button>
        <button class="primary-btn" type="button" @click="$emit('confirm')">确认支付</button>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
const buyerAccount = 'kvhmoj3832@sandbox.com'

defineProps<{
  amount: string
}>()

defineEmits<{
  confirm: []
  cancel: []
}>()

async function copyAccount() {
  await navigator.clipboard.writeText(buyerAccount)
}
</script>
