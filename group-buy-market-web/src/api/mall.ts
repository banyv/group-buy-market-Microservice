import { mallHttp, unwrapResponse } from './http'
import type {
  ApiResponse,
  CreatePayRequestDTO,
  QueryOrderListRequestDTO,
  QueryOrderListResponseDTO,
  RefundOrderRequestDTO,
  RefundOrderResponseDTO,
} from '@/types/api'

export async function createPayOrder(request: CreatePayRequestDTO): Promise<string> {
  const { data } = await mallHttp.post<ApiResponse<string>>(
    '/api/v1/alipay/create_pay_order',
    request,
  )

  return unwrapResponse(data, '创建支付订单失败')
}

export async function queryUserOrderList(
  request: QueryOrderListRequestDTO,
): Promise<QueryOrderListResponseDTO> {
  const { data } = await mallHttp.post<ApiResponse<QueryOrderListResponseDTO>>(
    '/api/v1/alipay/query_user_order_list',
    request,
  )

  return unwrapResponse(data, '查询订单列表失败')
}

export async function refundOrder(
  request: RefundOrderRequestDTO,
): Promise<RefundOrderResponseDTO> {
  const { data } = await mallHttp.post<ApiResponse<RefundOrderResponseDTO>>(
    '/api/v1/alipay/refund_order',
    request,
  )

  return unwrapResponse(data, '申请退款失败')
}

export async function weixinQrCodeTicketScene(sceneStr: string): Promise<string> {
  const { data } = await mallHttp.get<ApiResponse<string>>(
    '/api/v1/login/weixin_qrcode_ticket_scene',
    { params: { sceneStr } },
  )

  return unwrapResponse(data, '生成微信登录二维码失败')
}

export async function checkLoginScene(ticket: string, sceneStr: string): Promise<string | null> {
  const { data } = await mallHttp.get<ApiResponse<string>>('/api/v1/login/check_login_scene', {
    params: { ticket, sceneStr },
  })

  if (data.code === '0003') {
    return null
  }

  return unwrapResponse(data, '检查登录状态失败')
}

export async function activePayNotify(outTradeNo: string): Promise<string> {
  const { data } = await mallHttp.post<ApiResponse<string>>(
    '/api/v1/alipay/active_pay_notify',
    new URLSearchParams({ outTradeNo }),
    {
      headers: {
        'Content-Type': 'application/x-www-form-urlencoded',
      },
    },
  )

  return unwrapResponse(data, '主动回查支付状态失败')
}
