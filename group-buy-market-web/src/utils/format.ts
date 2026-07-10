export function formatAmount(amount: number | string | null | undefined): string {
  const value = Number(amount ?? 0)
  return Number.isFinite(value) ? value.toFixed(2) : String(amount ?? '')
}

export function formatIntegerAmount(amount: number | string | null | undefined): string {
  const value = Number(amount ?? 0)
  return Number.isFinite(value) ? value.toFixed(0) : String(amount ?? '')
}

export function obfuscateUserId(userId: string): string {
  if (!userId || userId.length <= 4) return userId || ''
  return `${userId.slice(0, 2)}${'*'.repeat(userId.length - 4)}${userId.slice(-2)}`
}

export function formatDateTime(time: string | null | undefined): string {
  if (!time) return ''
  const date = new Date(time)
  if (Number.isNaN(date.getTime())) return time

  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  const hours = String(date.getHours()).padStart(2, '0')
  const minutes = String(date.getMinutes()).padStart(2, '0')
  return `${year}-${month}-${day} ${hours}:${minutes}`
}

export function statusText(status: string): string {
  const statusMap: Record<string, string> = {
    CREATE: '新创建',
    PAY_WAIT: '等待支付',
    PAY_SUCCESS: '支付成功',
    DEAL_DONE: '交易完成',
    CLOSE: '已关闭',
    MARKET: '已成团',
    WAIT_REFUND: '退款中',
  }
  return statusMap[status] || status
}
