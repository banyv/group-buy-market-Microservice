import { defineStore } from 'pinia'
import { queryGroupBuyMarketConfig } from '@/api/market'
import { readApiError } from '@/api/http'
import type { GoodsMarketResponseDTO } from '@/types/api'

export const useMarketStore = defineStore('market', {
  state: () => ({
    config: null as GoodsMarketResponseDTO | null,
    loading: false,
    error: '',
  }),
  actions: {
    async loadMarketConfig(userId: string) {
      this.loading = true
      this.error = ''

      try {
        this.config = await queryGroupBuyMarketConfig({
          userId,
          source: import.meta.env.VITE_SOURCE,
          channel: import.meta.env.VITE_CHANNEL,
          goodsId: import.meta.env.VITE_GOODS_ID,
        })
      } catch (error) {
        this.error = readApiError(error, '加载团购配置失败')
        throw error
      } finally {
        this.loading = false
      }
    },
  },
})
