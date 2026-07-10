import { formatAmount } from './format'

export function extractPayAmount(payFormHtml: string, fallbackPrice: number | string): string {
  const container = document.createElement('div')
  container.innerHTML = payFormHtml

  const bizContentInput = container.querySelector<HTMLInputElement>('input[name="biz_content"]')
  if (bizContentInput?.value) {
    try {
      const bizContent = JSON.parse(bizContentInput.value) as { total_amount?: string }
      if (bizContent.total_amount) return bizContent.total_amount
    } catch {
      // Fall through to regex parsing.
    }
  }

  const match = payFormHtml.match(/"total_amount"\s*:\s*"?([0-9.]+)"?/)
  return match?.[1] || formatAmount(fallbackPrice)
}

export function insertAlipayForm(payFormHtml: string): void {
  document.querySelectorAll('[data-alipay-form-container="true"]').forEach((element) => element.remove())

  const container = document.createElement('div')
  container.dataset.alipayFormContainer = 'true'
  container.style.display = 'none'
  container.innerHTML = payFormHtml
  document.body.appendChild(container)
}

export function submitInsertedAlipayForm(): boolean {
  const form = document.querySelector<HTMLFormElement>('[data-alipay-form-container="true"] form')
  if (!form) return false
  form.submit()
  return true
}

export function clearInsertedAlipayForm(): void {
  document.querySelectorAll('[data-alipay-form-container="true"]').forEach((element) => element.remove())
}
