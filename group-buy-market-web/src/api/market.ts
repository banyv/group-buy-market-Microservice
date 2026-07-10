import { marketHttp, unwrapResponse } from './http'
import type {
  ApiResponse,
  GoodsMarketRequestDTO,
  GoodsMarketResponseDTO,
} from '@/types/api'

export async function queryGroupBuyMarketConfig(
  request: GoodsMarketRequestDTO,
): Promise<GoodsMarketResponseDTO> {
  const { data } = await marketHttp.post<ApiResponse<GoodsMarketResponseDTO>>(
    '/api/v1/gbm/index/query_group_buy_market_config',
    request,
  )

  return unwrapResponse(data, '查询团购配置失败')
}
