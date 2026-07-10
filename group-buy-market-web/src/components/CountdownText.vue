<template>
  <span>{{ text }}</span>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { formatCountdown, parseCountdown } from '@/utils/countdown'

const props = defineProps<{
  value: string
}>()

const remaining = ref(parseCountdown(props.value))
let timer: number | undefined

const text = computed(() => formatCountdown(remaining.value))

function start() {
  stop()
  timer = window.setInterval(() => {
    if (remaining.value <= 0) {
      stop()
      return
    }
    remaining.value -= 1
  }, 1000)
}

function stop() {
  if (timer !== undefined) {
    window.clearInterval(timer)
    timer = undefined
  }
}

watch(
  () => props.value,
  (value) => {
    remaining.value = parseCountdown(value)
    start()
  },
  { immediate: true },
)

onBeforeUnmount(stop)
</script>
