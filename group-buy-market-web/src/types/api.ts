export interface ApiResponse<T> {
  code: string
  info: string
  data?: T
}

export interface GoodsMarketRequestDTO {
  userId: string
  source: string
  channel: string
  goodsId: string
}

export interface GoodsMarketResponseDTO {
  activityId: number
  goods: GoodsInfo
  teamList: TeamInfo[]
  teamStatistic: TeamStatistic
}

export interface GoodsInfo {
  goodsId: string
  originalPrice: number
  deductionPrice: number
  payPrice: number
}

export interface TeamInfo {
  userId: string
  teamId: string
  activityId: number
  targetCount: number
  completeCount: number
  lockCount: number
  validStartTime: string
  validEndTime: string
  validTimeCountdown: string
  outTradeNo?: string
}

export interface TeamStatistic {
  allTeamCount: number
  allTeamCompleteCount: number
  allTeamUserCount: number
}

export interface CreatePayRequestDTO {
  userId: string
  productId: string
  teamId?: string | null
  activityId?: number
  marketType: number
}

export interface QueryOrderListRequestDTO {
  userId: string
  lastId: number | null
  pageSize: number
}

export interface QueryOrderListResponseDTO {
  orderList: OrderInfo[]
  hasMore: boolean
  lastId: number | null
}

export interface OrderInfo {
  id: number
  userId: string
  productId: string
  productName: string
  orderId: string
  orderTime: string
  totalAmount: number
  status: OrderStatus
  payUrl?: string
  marketType?: number
  marketDeductionAmount?: number
  payAmount?: number
  payTime?: string
}

export type OrderStatus =
  | 'CREATE'
  | 'PAY_WAIT'
  | 'PAY_SUCCESS'
  | 'DEAL_DONE'
  | 'CLOSE'
  | 'MARKET'
  | 'WAIT_REFUND'
  | string

export interface RefundOrderRequestDTO {
  userId: string
  orderId: string
}

export interface RefundOrderResponseDTO {
  success: boolean
  message: string
  orderId: string
}
