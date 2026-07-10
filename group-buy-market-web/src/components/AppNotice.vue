<template>
  <div v-if="message" :class="['app-notice', `app-notice--${type}`]">
    {{ message }}
  </div>
</template>

<script setup lang="ts">
defineProps<{
  message: string
  type?: 'info' | 'success' | 'error'
}>()
</script>
