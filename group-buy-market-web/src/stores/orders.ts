import { defineStore } from 'pinia'
import { queryUserOrderList } from '@/api/mall'
import { readApiError } from '@/api/http'
import type { OrderInfo } from '@/types/api'

export const useOrderStore = defineStore('orders', {
  state: () => ({
    orders: [] as OrderInfo[],
    lastId: null as number | null,
    pageSize: 10,
    hasMore: true,
    loading: false,
    error: '',
  }),
  actions: {
    reset() {
      this.orders = []
      this.lastId = null
      this.hasMore = true
      this.error = ''
    },
    async loadMore(userId: string) {
      if (this.loading || !this.hasMore) return

      this.loading = true
      this.error = ''

      try {
        const result = await queryUserOrderList({
          userId,
          lastId: this.lastId,
          pageSize: this.pageSize,
        })
        this.orders.push(...result.orderList)
        this.hasMore = result.hasMore
        this.lastId = result.lastId
      } catch (error) {
        this.error = readApiError(error, '加载订单列表失败')
        throw error
      } finally {
        this.loading = false
      }
    },
    async refresh(userId: string) {
      this.reset()
      await this.loadMore(userId)
    },
  },
})
