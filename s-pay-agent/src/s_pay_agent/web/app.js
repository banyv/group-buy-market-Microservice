'use strict'

const IDENTIFIER_PATTERN = /^[A-Za-z0-9_:-]{1,128}$/
const REQUEST_TIMEOUT_MS = 180000
const READINESS_TIMEOUT_MS = 8000
const READINESS_INTERVAL_MS = 30000

const state = {
  token: '',
  lastPayload: null,
  lastResult: null,
  diagnosisController: null,
  readinessRunning: false,
}

const elements = {
  form: document.querySelector('#diagnosis-form'),
  message: document.querySelector('#message'),
  preciseConditions: document.querySelector('#precise-conditions'),
  orderId: document.querySelector('#order-id'),
  outTradeNo: document.querySelector('#out-trade-no'),
  teamId: document.querySelector('#team-id'),
  userId: document.querySelector('#user-id'),
  formError: document.querySelector('#form-error'),
  diagnoseButton: document.querySelector('#diagnose-button'),
  resetButton: document.querySelector('#reset-button'),
  refreshReadiness: document.querySelector('#refresh-readiness'),
  readinessIndicator: document.querySelector('#readiness-indicator'),
  readinessLabel: document.querySelector('#readiness-label'),
  readinessTime: document.querySelector('#readiness-time'),
  dependencyList: document.querySelector('#dependency-list'),
  agentName: document.querySelector('#agent-name'),
  resultEmpty: document.querySelector('#result-empty'),
  resultLoading: document.querySelector('#result-loading'),
  resultError: document.querySelector('#result-error'),
  resultErrorTitle: document.querySelector('#result-error-title'),
  resultErrorDetail: document.querySelector('#result-error-detail'),
  resultContent: document.querySelector('#result-content'),
  errorAccessButton: document.querySelector('#error-access-button'),
  copyResult: document.querySelector('#copy-result'),
  outcomeBadge: document.querySelector('#outcome-badge'),
  confidenceBadge: document.querySelector('#confidence-badge'),
  diagnosisCode: document.querySelector('#diagnosis-code'),
  conclusion: document.querySelector('#conclusion'),
  directCause: document.querySelector('#direct-cause'),
  diagnosedAt: document.querySelector('#diagnosed-at'),
  identityList: document.querySelector('#identity-list'),
  orderPathSection: document.querySelector('#order-path-section'),
  executionSummary: document.querySelector('#execution-summary'),
  orderPathState: document.querySelector('#order-path-state'),
  orderPathList: document.querySelector('#order-path-list'),
  shadowComparisonSection: document.querySelector('#shadow-comparison-section'),
  shadowComparisonText: document.querySelector('#shadow-comparison-text'),
  candidateSection: document.querySelector('#candidate-section'),
  candidateBody: document.querySelector('#candidate-body'),
  evidenceEmpty: document.querySelector('#evidence-empty'),
  evidenceTable: document.querySelector('#evidence-table'),
  evidenceBody: document.querySelector('#evidence-body'),
  recommendationList: document.querySelector('#recommendation-list'),
  missingSection: document.querySelector('#missing-section'),
  missingList: document.querySelector('#missing-list'),
  renderedMessage: document.querySelector('#rendered-message'),
  rawJson: document.querySelector('#raw-json'),
  requestId: document.querySelector('#request-id'),
  accessDialog: document.querySelector('#access-dialog'),
  accessForm: document.querySelector('#access-form'),
  operatorId: document.querySelector('#operator-id'),
  bearerToken: document.querySelector('#bearer-token'),
  cancelAccess: document.querySelector('#cancel-access'),
  toast: document.querySelector('#toast'),
}

const dependencyNames = {
  mall_mysql: '商城 MySQL',
  mall_consume_audit: '商城消费审计表',
  market_mysql: '拼团 MySQL',
  rabbitmq: 'RabbitMQ',
  consume_audit_enforcement: '消费审计启用时间',
  'model-api': 'GPT 诊断模型配置',
  'model-finetuned': 'Qwen 兜底模型配置',
  'internal-tool-http': '内部只读工具通道',
  'group-buy-market': '拼团服务',
  's-pay-mall': '商城服务',
}

const toolNames = {
  query_pay_order: '查询商城支付单',
  query_pay_orders_by_user: '按用户查询商城订单',
  query_group_buy_order_items: '查询拼团子单',
  query_group_buy_order: '查询拼团主单',
  query_notify_tasks: '查询通知任务',
  query_consume_audit: '查询商城消费审计',
  query_queue_health: '检查 RabbitMQ 队列',
  query_service_health: '检查 Java 服务健康',
}

const identityNames = {
  order_id: 'orderId',
  out_trade_no: 'outTradeNo',
  internal_order_id: '拼团内部订单号',
  team_id: 'teamId',
  user_id: 'userId',
}

class ApiError extends Error {
  constructor(status, payload) {
    super(`HTTP ${status}`)
    this.status = status
    this.payload = payload
  }
}

initialize()

function initialize() {
  const params = new URLSearchParams(window.location.search)
  if (params.get('embed') === '1') document.body.classList.add('is-embedded')

  elements.operatorId.value = readOperatorId()
  bindEvents()
  refreshSystemStatus()
  window.setInterval(refreshSystemStatus, READINESS_INTERVAL_MS)
}

function bindEvents() {
  elements.form.addEventListener('submit', handleSubmit)
  elements.form.addEventListener('reset', () => {
    window.setTimeout(() => {
      elements.preciseConditions.open = false
      hideFormError()
      state.lastPayload = null
      state.lastResult = null
      showResultState('empty')
    }, 0)
  })
  elements.refreshReadiness.addEventListener('click', refreshSystemStatus)
  elements.copyResult.addEventListener('click', copyDiagnosis)
  elements.errorAccessButton.addEventListener('click', openAccessDialog)
  document.querySelector('#access-button').addEventListener('click', openAccessDialog)
  document.querySelector('#access-button-compact').addEventListener('click', openAccessDialog)
  elements.cancelAccess.addEventListener('click', () => elements.accessDialog.close())
  elements.accessForm.addEventListener('submit', applyAccessSettings)
}

async function handleSubmit(event) {
  event.preventDefault()
  const payload = buildPayload()
  if (!payload) return
  await runDiagnosis(payload)
}

function buildPayload() {
  hideFormError()
  const payload = compactObject({
    message: elements.message.value.trim(),
    order_id: elements.orderId.value.trim(),
    out_trade_no: elements.outTradeNo.value.trim(),
    team_id: elements.teamId.value.trim(),
    user_id: elements.userId.value.trim(),
  })

  if (Object.keys(payload).length === 0) {
    showFormError('请填写问题描述，或展开精确查询条件填写至少一个业务标识。')
    elements.message.focus()
    return null
  }

  for (const key of ['order_id', 'out_trade_no', 'team_id', 'user_id']) {
    if (payload[key] && !IDENTIFIER_PATTERN.test(payload[key])) {
      showFormError(`${key} 只能包含字母、数字、下划线、冒号和短横线。`)
      return null
    }
  }
  return payload
}

async function runDiagnosis(payload) {
  if (state.diagnosisController) state.diagnosisController.abort()
  state.diagnosisController = new AbortController()
  state.lastPayload = payload
  elements.diagnoseButton.disabled = true
  elements.diagnoseButton.textContent = '诊断中'
  showResultState('loading')

  try {
    const result = await fetchJson(
      '/diagnose',
      {
        method: 'POST',
        body: JSON.stringify(payload),
        signal: state.diagnosisController.signal,
      },
      REQUEST_TIMEOUT_MS,
    )
    state.lastResult = result
    renderResult(result)
  } catch (error) {
    if (error.name === 'AbortError') {
      renderRequestError('请求超时', '诊断超过 180 秒未完成，请检查依赖状态后重试。', false)
    } else if (error instanceof ApiError) {
      renderApiError(error)
    } else {
      renderRequestError('无法连接 Agent', '请确认 S Pay Agent 已在 8808 端口启动。', false)
    }
  } finally {
    elements.diagnoseButton.disabled = false
    elements.diagnoseButton.textContent = '开始诊断'
    state.diagnosisController = null
  }
}

async function refreshSystemStatus() {
  if (state.readinessRunning) return
  state.readinessRunning = true
  elements.refreshReadiness.disabled = true
  try {
    const [readiness, info] = await Promise.all([
      fetchJson('/ready', { method: 'GET' }, READINESS_TIMEOUT_MS),
      fetchJson('/info', { method: 'GET' }, READINESS_TIMEOUT_MS),
    ])
    renderReadiness(readiness)
    if (info.default_agent) elements.agentName.textContent = info.default_agent
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      renderReadinessError('未授权', '访问令牌未通过验证', 'status-down')
    } else {
      renderReadinessError('不可用', 'Agent 或依赖状态接口无法访问', 'status-down')
    }
  } finally {
    state.readinessRunning = false
    elements.refreshReadiness.disabled = false
  }
}

function renderReadiness(readiness) {
  const degraded = readiness.status !== 'ready'
  elements.readinessIndicator.className = `status-dot ${degraded ? 'status-degraded' : 'status-ready'}`
  elements.readinessLabel.textContent = degraded ? '部分依赖不可用' : '全部就绪'
  elements.readinessTime.textContent = formatTime(new Date())
  clearElement(elements.dependencyList)

  for (const dependency of readiness.dependencies || []) {
    const item = document.createElement('span')
    item.className = 'dependency-item'
    if (dependency.detail) item.title = String(dependency.detail)

    const dot = document.createElement('span')
    dot.className = `status-dot dep-${toClassName(dependency.status)}`
    dot.setAttribute('aria-hidden', 'true')

    const label = document.createElement('span')
    const name = dependencyNames[dependency.name] || dependency.name
    label.textContent = `${name} · ${dependencyStatusLabel(dependency.status)}`
    item.append(dot, label)
    elements.dependencyList.append(item)
  }
}

function renderReadinessError(label, detail, className) {
  elements.readinessIndicator.className = `status-dot ${className}`
  elements.readinessLabel.textContent = label
  elements.readinessTime.textContent = formatTime(new Date())
  clearElement(elements.dependencyList)
  const item = document.createElement('span')
  item.className = 'dependency-item'
  item.textContent = detail
  elements.dependencyList.append(item)
}

function renderResult(result) {
  showResultState('content')
  elements.copyResult.hidden = false
  elements.outcomeBadge.textContent = result.outcome || 'UNKNOWN'
  elements.outcomeBadge.className = `badge ${outcomeClass(result.outcome)}`.trim()
  elements.confidenceBadge.textContent = `置信度 ${confidenceLabel(result.confidence)}`
  elements.confidenceBadge.className = `badge ${confidenceClass(result.confidence)}`
  elements.diagnosisCode.textContent = result.diagnosis_code || '--'
  elements.conclusion.textContent = result.conclusion || '暂无结论'
  elements.directCause.textContent = result.direct_cause || '暂无直接原因'
  elements.diagnosedAt.textContent = formatDateTime(result.diagnosed_at)
  elements.requestId.textContent = result.request_id || '--'
  elements.renderedMessage.textContent = result.rendered_message || '--'
  elements.rawJson.textContent = JSON.stringify(result, null, 2)

  renderStage(result.current_stage)
  renderIdentity(result.resolved_identity || {})
  renderOrderPath(result.order_path, result.execution_summary)
  renderShadowComparison(result.shadow_comparison)
  renderCandidates(result.candidate_orders || [])
  renderEvidence(result.evidence || [])
  renderRecommendations(result.recommendations || [])
  renderMissingEvidence(result.missing_evidence || [])
}

function renderStage(currentStage) {
  for (const stage of document.querySelectorAll('.stage-track [data-stage]')) {
    stage.classList.toggle('active', stage.dataset.stage === currentStage)
  }
}

function renderIdentity(identity) {
  clearElement(elements.identityList)
  let count = 0
  for (const [key, label] of Object.entries(identityNames)) {
    if (identity[key] === null || identity[key] === undefined || identity[key] === '') continue
    count += 1
    const wrapper = document.createElement('div')
    wrapper.className = 'identity-item'
    const term = document.createElement('dt')
    term.textContent = label
    const value = document.createElement('dd')
    value.textContent = String(identity[key])
    wrapper.append(term, value)
    elements.identityList.append(wrapper)
  }
  if (count === 0) {
    const wrapper = document.createElement('div')
    wrapper.className = 'identity-item'
    const term = document.createElement('dt')
    term.textContent = '关联结果'
    const value = document.createElement('dd')
    value.textContent = '未解析到业务身份'
    wrapper.append(term, value)
    elements.identityList.append(wrapper)
  }
}

function renderOrderPath(orderPath, executionSummary) {
  const visible = Boolean(
    (orderPath && orderPath.state && orderPath.state !== 'not_requested') || executionSummary,
  )
  elements.orderPathSection.hidden = !visible
  clearElement(elements.orderPathList)
  if (!visible) return

  renderExecutionSummary(executionSummary)
  if (!orderPath || !orderPath.state || orderPath.state === 'not_requested') {
    elements.orderPathState.textContent = '模型尚未完成固定订单链采集。'
    return
  }

  const stateText = {
    complete: '订单关联证据已完整采集',
    partial: '订单链路存在缺失证据，需要人工复核',
    not_found: '未找到可关联的订单记录',
    conflict: '订单关联到多个拼团对象，已停止合并诊断',
  }
  const verification = orderPath.downstream_verification
  const verificationText = verification
    ? `；下游验证：${downstreamStatusLabel(verification.status)}${verification.detail ? `（${verification.detail}）` : ''}`
    : ''
  elements.orderPathState.textContent = `${stateText[orderPath.state] || orderPath.state}${verificationText}`
  for (const step of orderPath.steps || []) {
    const item = document.createElement('li')
    item.className = `order-path-step status-${toClassName(step.status)}`
    const requirement = step.required ? '必需' : '辅助'
    const detail = step.detail ? `：${step.detail}` : ''
    item.textContent = `${toolNames[step.tool] || step.tool}（${requirement}）- ${toolStatusLabel(step.status)}${detail}`
    elements.orderPathList.append(item)
  }
}

function renderExecutionSummary(summary) {
  if (!summary || !summary.first_plan_action) {
    elements.executionSummary.hidden = true
    elements.executionSummary.textContent = ''
    return
  }
  const action = summary.first_plan_action === 'collect_order_path'
    ? '模型已下发固定订单链采集任务'
    : `模型首个动作：${summary.first_plan_action}`
  const backend = summary.model_backend ? `；模型后端：${summary.model_backend}` : ''
  const reason = summary.first_plan_reason ? `；任务原因：${summary.first_plan_reason}` : ''
  const pathState = summary.order_path_state ? `；工作流状态：${orderPathStateLabel(summary.order_path_state)}` : ''
  elements.executionSummary.textContent = `${action}${backend}${reason}${pathState}`
  elements.executionSummary.hidden = false
}

function renderShadowComparison(comparison) {
  elements.shadowComparisonSection.hidden = !comparison
  if (!comparison) return
  const state = comparison.matches_model ? '一致' : '不一致，需人工复核'
  elements.shadowComparisonText.textContent =
    `模型：${state}；规则基准为 ${comparison.reference_diagnosis_code} / ${comparison.reference_current_stage}`
}

function renderCandidates(candidates) {
  clearElement(elements.candidateBody)
  elements.candidateSection.hidden = candidates.length === 0
  for (const candidate of candidates) {
    const row = document.createElement('tr')
    appendCell(row, candidate.order_id, true)
    appendCell(row, candidate.product_name || '--')
    appendCell(row, candidate.status || '--')
    appendCell(row, formatMoney(candidate.pay_amount))
    appendCell(row, formatDateTime(candidate.order_time))
    const actionCell = document.createElement('td')
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'button button-muted'
    button.textContent = '诊断'
    button.addEventListener('click', () => diagnoseCandidate(candidate.order_id))
    actionCell.append(button)
    row.append(actionCell)
    elements.candidateBody.append(row)
  }
}

function diagnoseCandidate(orderId) {
  elements.orderId.value = orderId
  elements.outTradeNo.value = ''
  elements.teamId.value = ''
  elements.userId.value = ''
  const payload = { order_id: orderId }
  const message = state.lastPayload && state.lastPayload.message
  if (message) payload.message = message
  runDiagnosis(payload)
}

function renderEvidence(evidence) {
  clearElement(elements.evidenceBody)
  elements.evidenceEmpty.hidden = evidence.length > 0
  elements.evidenceTable.hidden = evidence.length === 0
  for (const item of evidence) {
    const row = document.createElement('tr')
    appendCell(row, item.source || '--')
    appendCell(row, item.record || '--')
    appendCell(row, item.field || '--', true)
    appendCell(row, formatValue(item.value), true)
    appendCell(row, item.meaning || '--')
    elements.evidenceBody.append(row)
  }
}

function renderRecommendations(recommendations) {
  clearElement(elements.recommendationList)
  if (recommendations.length === 0) {
    const empty = document.createElement('li')
    empty.className = 'section-empty'
    empty.textContent = '当前结果没有人工处理建议'
    elements.recommendationList.append(empty)
    return
  }

  for (const recommendation of recommendations) {
    const item = document.createElement('li')
    item.className = `recommendation-item priority-${toClassName(recommendation.priority)}`
    const priority = document.createElement('span')
    priority.className = 'recommendation-priority'
    priority.textContent = recommendation.priority || 'UNKNOWN'
    const text = document.createElement('div')
    text.className = 'recommendation-text'
    const action = document.createElement('strong')
    action.textContent = recommendation.action || '--'
    const reason = document.createElement('span')
    reason.textContent = recommendation.reason || '--'
    text.append(action, reason)
    item.append(priority, text)
    elements.recommendationList.append(item)
  }
}

function renderMissingEvidence(missingEvidence) {
  clearElement(elements.missingList)
  elements.missingSection.hidden = missingEvidence.length === 0
  for (const missing of missingEvidence) {
    const item = document.createElement('li')
    item.textContent = String(missing)
    elements.missingList.append(item)
  }
}

function renderApiError(error) {
  if (error.status === 401) {
    renderRequestError('访问未授权', '请填写正确的 Bearer Token 后重新诊断。', true)
    return
  }
  if (error.status === 422) {
    const details = Array.isArray(error.payload && error.payload.detail)
      ? error.payload.detail.map((item) => item.msg).filter(Boolean).join('；')
      : '请求字段未通过校验。'
    renderRequestError('请求参数错误', details || '请求字段未通过校验。', false)
    return
  }
  renderRequestError('Agent 执行失败', `服务返回 HTTP ${error.status}，请稍后重试。`, false)
}

function renderRequestError(title, detail, showAccess) {
  showResultState('error')
  elements.resultErrorTitle.textContent = title
  elements.resultErrorDetail.textContent = detail
  elements.errorAccessButton.hidden = !showAccess
}

function showResultState(name) {
  elements.resultEmpty.hidden = name !== 'empty'
  elements.resultLoading.hidden = name !== 'loading'
  elements.resultError.hidden = name !== 'error'
  elements.resultContent.hidden = name !== 'content'
  elements.copyResult.hidden = name !== 'content'
}

function openAccessDialog() {
  elements.operatorId.value = readOperatorId()
  elements.bearerToken.value = state.token
  if (!elements.accessDialog.open) elements.accessDialog.showModal()
}

function applyAccessSettings(event) {
  event.preventDefault()
  const operatorId = elements.operatorId.value.trim()
  writeOperatorId(operatorId)
  state.token = elements.bearerToken.value.trim()
  elements.accessDialog.close()
  showToast('访问设置已应用')
  refreshSystemStatus()
}

async function copyDiagnosis() {
  if (!state.lastResult) return
  const content = state.lastResult.rendered_message || JSON.stringify(state.lastResult, null, 2)
  try {
    await navigator.clipboard.writeText(content)
    showToast('诊断结论已复制')
  } catch (_error) {
    const textarea = document.createElement('textarea')
    textarea.value = content
    textarea.setAttribute('readonly', '')
    textarea.className = 'clipboard-helper'
    document.body.append(textarea)
    textarea.select()
    document.execCommand('copy')
    textarea.remove()
    showToast('诊断结论已复制')
  }
}

async function fetchJson(path, options, timeoutMs) {
  const timeoutController = new AbortController()
  const timeout = window.setTimeout(() => timeoutController.abort(), timeoutMs)
  const externalSignal = options.signal
  const abortFromExternal = () => timeoutController.abort()
  if (externalSignal) externalSignal.addEventListener('abort', abortFromExternal, { once: true })

  const headers = new Headers(options.headers || {})
  headers.set('Accept', 'application/json')
  if (options.body) headers.set('Content-Type', 'application/json')
  const operatorId = readOperatorId()
  if (operatorId) headers.set('X-Operator-Id', operatorId)
  if (state.token) headers.set('Authorization', `Bearer ${state.token}`)

  try {
    const response = await fetch(path, {
      ...options,
      headers,
      signal: timeoutController.signal,
    })
    const text = await response.text()
    let payload = null
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch (_error) {
        payload = { detail: text }
      }
    }
    if (!response.ok) throw new ApiError(response.status, payload)
    return payload
  } finally {
    window.clearTimeout(timeout)
    if (externalSignal) externalSignal.removeEventListener('abort', abortFromExternal)
  }
}

function appendCell(row, value, code = false) {
  const cell = document.createElement('td')
  if (code) {
    const codeElement = document.createElement('code')
    codeElement.textContent = value === null || value === undefined ? '--' : String(value)
    cell.append(codeElement)
  } else {
    cell.textContent = value === null || value === undefined ? '--' : String(value)
  }
  row.append(cell)
}

function compactObject(value) {
  return Object.fromEntries(Object.entries(value).filter(([, item]) => item !== ''))
}

function clearElement(element) {
  while (element.firstChild) element.removeChild(element.firstChild)
}

function showFormError(message) {
  elements.formError.textContent = message
  elements.formError.hidden = false
}

function hideFormError() {
  elements.formError.textContent = ''
  elements.formError.hidden = true
}

function showToast(message) {
  elements.toast.textContent = message
  elements.toast.hidden = false
  window.clearTimeout(showToast.timeout)
  showToast.timeout = window.setTimeout(() => {
    elements.toast.hidden = true
  }, 2200)
}

function readOperatorId() {
  try {
    return window.sessionStorage.getItem('s-pay-agent-operator-id') || ''
  } catch (_error) {
    return ''
  }
}

function writeOperatorId(value) {
  try {
    if (value) window.sessionStorage.setItem('s-pay-agent-operator-id', value)
    else window.sessionStorage.removeItem('s-pay-agent-operator-id')
  } catch (_error) {
    // Session storage can be unavailable in hardened browser profiles.
  }
}

function dependencyStatusLabel(status) {
  if (status === 'up') return '正常'
  if (status === 'down') return '异常'
  if (status === 'not_configured') return '未配置'
  return status || '未知'
}

function toolStatusLabel(status) {
  if (status === 'success') return '成功'
  if (status === 'not_found') return '未找到记录'
  if (status === 'unavailable') return '不可用'
  if (status === 'invalid') return '结果无效'
  return status || '未知'
}

function orderPathStateLabel(state) {
  const labels = {
    complete: '已完整采集',
    partial: '证据不完整',
    not_found: '未找到订单',
    conflict: '身份冲突',
    not_requested: '未采集',
  }
  return labels[state] || state || '未知'
}

function downstreamStatusLabel(status) {
  const labels = {
    CONFIRMED: '已确认闭环',
    PENDING: '等待下游处理',
    FAILED: '下游处理失败',
    UNAVAILABLE: '下游证据不可用',
    HISTORICAL_UNVERIFIED: '历史订单无法证明',
    NOT_APPLICABLE: '当前无需下游验证',
  }
  return labels[status] || status || '未知'
}

function outcomeClass(outcome) {
  if (outcome === 'DIAGNOSED') return ''
  if (outcome === 'PARTIAL' || outcome === 'NEEDS_SELECTION' || outcome === 'NEEDS_INPUT') {
    return 'badge-warning'
  }
  if (outcome === 'NOT_FOUND') return 'badge-danger'
  return 'badge-neutral'
}

function confidenceClass(confidence) {
  if (confidence === 'HIGH') return ''
  if (confidence === 'MEDIUM') return 'badge-warning'
  return 'badge-neutral'
}

function confidenceLabel(confidence) {
  if (confidence === 'HIGH') return '高'
  if (confidence === 'MEDIUM') return '中'
  if (confidence === 'LOW') return '低'
  return confidence || '未知'
}

function formatValue(value) {
  if (value === null || value === undefined) return '--'
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value)
    } catch (_error) {
      return String(value)
    }
  }
  return String(value)
}

function formatMoney(value) {
  if (value === null || value === undefined || value === '') return '--'
  const amount = Number(value)
  if (!Number.isFinite(amount)) return String(value)
  return new Intl.NumberFormat('zh-CN', {
    style: 'currency',
    currency: 'CNY',
  }).format(amount)
}

function formatDateTime(value) {
  if (!value) return '--'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(date)
}

function formatTime(value) {
  return new Intl.DateTimeFormat('zh-CN', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).format(value)
}

function toClassName(value) {
  return String(value || 'unknown').toLowerCase().replaceAll('_', '-')
}
