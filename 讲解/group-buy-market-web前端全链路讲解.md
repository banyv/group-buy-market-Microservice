# group-buy-market-web 前端全链路讲解

这份文档专门讲 `group-buy-market-web` 这个前端工程。

它不是旧版 `s-pay-mall-ddd/docs/nginx/html` 那种静态 HTML 页面，而是一个完整的 Vue 前端项目：

```text
Vue 3
+ Vite
+ TypeScript
+ Pinia
+ Vue Router
+ Axios
```

大白话说，它就是整个拼团交易项目的“用户操作入口”。用户登录、看商品、看拼团价、点单独购买、点拼团购买、查订单、申请退单、主动查支付状态，都是从这里发起的。

它后面连着两个后端服务：

```text
group-buy-market-web
  -> s-pay-mall-ddd        商城服务：登录、支付、订单、退款
  -> group-buy-market      拼团服务：首页试算、拼团配置
```

所以学这个前端，不要只盯着 Vue 语法，要按这条线看：

```text
用户点页面
 -> Vue 页面接住
 -> Store 管状态
 -> API 发请求
 -> 后端 Controller 接口
 -> 后端返回数据
 -> 页面重新渲染
```

---

## 1. 项目整体结构：先知道每层干什么

`group-buy-market-web/src` 下面主要分成这几类：

```text
main.ts                 前端启动入口
App.vue                 根组件，承载整个应用
router/index.ts         页面路由和登录拦截

views/                  页面
  LoginView.vue         登录页
  HomeView.vue          首页商品 + 拼团 + 支付
  OrdersView.vue        我的订单 + 退单
  PayCallbackTestView.vue 主动支付回查测试页

stores/                 Pinia 状态管理
  auth.ts               登录态
  market.ts             首页拼团试算数据
  orders.ts             订单列表分页数据

api/                    后端请求封装
  http.ts               Axios 基础封装
  mall.ts               商城服务接口
  market.ts             拼团服务接口

utils/                  小工具
  cookie.ts             cookie 读写
  fingerprint.ts        浏览器指纹
  payment.ts            支付宝表单处理
  format.ts             金额、时间、状态格式化
  countdown.ts          倒计时处理

components/             公共组件
  AppNotice.vue         提示信息
  CountdownText.vue     倒计时文本
  PaymentConfirmModal.vue 支付确认弹窗
```

你可以把它理解成一家店：

```text
views 是店面，用户看到和点击的地方。
stores 是柜台账本，记录当前用户、商品、订单。
api 是电话，负责打给后端。
utils 是小工具箱，处理 cookie、金额、支付表单这些杂活。
router 是门卫，判断你能不能进某个页面。
```

---

## 2. 启动入口：main.ts 怎么把应用跑起来

入口文件是：

```text
group-buy-market-web/src/main.ts
```

核心代码：

```ts
createApp(App).use(createPinia()).use(router).mount('#app')
```

大白话拆开：

```text
createApp(App)
  创建一个 Vue 应用，根组件是 App.vue。

use(createPinia())
  挂上 Pinia，后面 auth、market、orders 这些 Store 才能用。

use(router)
  挂上 Vue Router，前端才能有 /login、/orders 这些页面路径。

mount('#app')
  把整个 Vue 应用塞到 index.html 里的 #app 节点上。
```

所以前端启动链路是：

```text
index.html
 -> main.ts
 -> App.vue
 -> router
 -> 对应的 views 页面
```

延伸知识点：为什么不是每个页面一个 HTML？

这是单页应用，也就是 SPA。浏览器一开始加载一个 `index.html`，后面页面切换主要由 Vue Router 控制，不是真的每次都从服务器请求一个新 HTML。

---

## 3. 路由守卫：router/index.ts 怎么拦截未登录用户

路由文件是：

```text
group-buy-market-web/src/router/index.ts
```

它定义了 4 个页面：

```text
/login              登录页
/                   首页商品页
/orders             我的订单页
/pay-callback-test  主动支付回查测试页
```

其中 `/login` 是公开页面：

```ts
{
  path: '/login',
  name: 'login',
  component: LoginView,
  meta: { public: true },
}
```

其他页面都需要登录。

关键代码是路由守卫：

```ts
router.beforeEach((to) => {
  const authStore = useAuthStore()
  authStore.refreshFromCookie()

  if (to.meta.public) {
    if (to.name === 'login' && authStore.isLoggedIn) {
      return { name: 'home' }
    }
    return true
  }

  if (!authStore.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }

  return true
})
```

大白话：

```text
每次切页面之前，先看看 cookie 里有没有 loginToken。

如果要去 /login：
  已登录，就别再看登录页了，直接回首页。
  没登录，可以进入登录页。

如果要去其他页面：
  有 loginToken，放行。
  没 loginToken，跳到 /login，并把原本想去的地址放进 redirect。
```

为什么要带 `redirect`？

比如用户直接访问：

```text
/orders
```

但是他没登录，就会先跳到：

```text
/login?redirect=/orders
```

登录成功后，再跳回 `/orders`，用户体验更自然。

---

## 4. 请求封装：http.ts 怎么区分商城和拼团两个后端

请求基础封装在：

```text
group-buy-market-web/src/api/http.ts
```

它创建了两个 axios 客户端：

```ts
export const mallHttp = createClient(import.meta.env.VITE_MALL_API_BASE)
export const marketHttp = createClient(import.meta.env.VITE_MARKET_API_BASE)
```

环境变量在 `.env.development`：

```text
VITE_MALL_API_BASE=/mall-api
VITE_MARKET_API_BASE=/market-api
VITE_GOODS_ID=9890001
VITE_SOURCE=s01
VITE_CHANNEL=c01
```

大白话：

```text
mallHttp
  专门打商城服务 s-pay-mall-ddd。
  登录、支付、订单、退款都走它。

marketHttp
  专门打拼团服务 group-buy-market。
  首页试算、拼团配置走它。
```

开发环境里，Vite 代理会把：

```text
/mall-api    -> http://127.0.0.1:8080
/market-api  -> http://127.0.0.1:8091
```

所以前端代码里不用写死后端完整地址。

### 请求自动带登录 token

`http.ts` 里有请求拦截器：

```ts
client.interceptors.request.use((config) => withLoginToken(config))
```

`withLoginToken` 会从 cookie 里拿 `loginToken`：

```ts
headers.set('Authorization', `Bearer ${token}`)
headers.set('X-Login-Token', token)
```

大白话：

```text
前端每次请求后端，都顺手把 loginToken 放到请求头里。
这样后端就知道这次请求是谁发的。
```

注意：在这个教学项目里，`loginToken` 基本就当 `userId` 用。生产项目里不能这么简单，真实系统一般会用 JWT、Session 或服务端 token 表。

### 响应统一拆包

后端返回格式大概是：

```ts
interface ApiResponse<T> {
  code: string
  info: string
  data?: T
}
```

`unwrapResponse` 做统一判断：

```text
code = 0000
  成功，返回 data。

code = 0003
  登录失效，删 cookie，跳登录。

其他 code
  抛 ApiError，让页面显示错误。
```

好处是页面不用每次都写一遍：

```text
if code != 0000 怎么办？
data 为空怎么办？
登录失效怎么办？
```

这些都交给 `http.ts` 统一处理。

---

## 5. API 层：mall.ts 和 market.ts 分别打谁

### 5.1 mall.ts：商城服务接口

文件：

```text
group-buy-market-web/src/api/mall.ts
```

它负责商城服务，也就是 `s-pay-mall-ddd`：

```text
createPayOrder
  POST /api/v1/alipay/create_pay_order
  创建支付订单，返回支付宝表单 HTML。

queryUserOrderList
  POST /api/v1/alipay/query_user_order_list
  查询我的订单列表。

refundOrder
  POST /api/v1/alipay/refund_order
  申请退单退款。

weixinQrCodeTicketScene
  GET /api/v1/login/weixin_qrcode_ticket_scene
  生成带浏览器指纹 sceneStr 的微信二维码 ticket。

checkLoginScene
  GET /api/v1/login/check_login_scene
  轮询二维码是否扫码登录成功。

activePayNotify
  POST /api/v1/alipay/active_pay_notify
  主动查询支付宝支付状态，补偿支付回调。
```

大白话：

```text
只要是“商城自己管的事”，就放 mall.ts。
比如登录、创建支付单、查订单、退单、主动查支付宝。
```

### 5.2 market.ts：拼团服务接口

文件：

```text
group-buy-market-web/src/api/market.ts
```

它只有一个核心方法：

```text
queryGroupBuyMarketConfig
  POST /api/v1/gbm/index/query_group_buy_market_config
```

它负责首页试算。

请求参数：

```ts
interface GoodsMarketRequestDTO {
  userId: string
  source: string
  channel: string
  goodsId: string
}
```

返回值：

```ts
interface GoodsMarketResponseDTO {
  activityId: number
  goods: GoodsInfo
  teamList: TeamInfo[]
  teamStatistic: TeamStatistic
}
```

大白话：

```text
前端告诉后端：
  我是谁 userId
  我从哪个来源 source 来
  我从哪个渠道 channel 来
  我看哪个商品 goodsId

拼团服务返回：
  这个商品当前拼团价是多少
  有哪些可参加的队伍
  当前活动有多少队伍、多少人参与
```

---

## 6. Store 层：Pinia 是前端的小账本

Vue 页面直接保存所有状态也可以，但页面一复杂就乱。

所以这个项目用了 Pinia，把一些跨页面或复杂状态放进 Store。

### 6.1 auth.ts：登录态账本

文件：

```text
group-buy-market-web/src/stores/auth.ts
```

核心状态：

```ts
state: () => ({
  userId: getCookie('loginToken'),
})
```

它有三个动作：

```text
setLoginToken(token)
  登录成功后写 cookie，并更新 userId。

refreshFromCookie()
  从 cookie 重新读取 loginToken。

logout()
  删除 cookie，并清空 userId。
```

大白话：

```text
auth.ts 就管一件事：当前浏览器有没有登录，登录的人是谁。
```

### 6.2 market.ts：首页试算账本

文件：

```text
group-buy-market-web/src/stores/market.ts
```

它保存：

```text
config    首页试算结果
loading   是否加载中
error     错误信息
```

核心动作：

```ts
async loadMarketConfig(userId: string) {
  this.config = await queryGroupBuyMarketConfig({
    userId,
    source: import.meta.env.VITE_SOURCE,
    channel: import.meta.env.VITE_CHANNEL,
    goodsId: import.meta.env.VITE_GOODS_ID,
  })
}
```

大白话：

```text
首页打开后，market.ts 拿当前用户 + 固定商品配置，去拼团服务试算价格。
```

为什么 source/channel/goodsId 放环境变量？

因为这个前端目前是一个固定商品的演示商城。商品 ID、来源、渠道不是用户手填的，而是部署时配置好。

### 6.3 orders.ts：订单分页账本

文件：

```text
group-buy-market-web/src/stores/orders.ts
```

它保存：

```text
orders    当前已经加载的订单
lastId    下一页游标
pageSize  每页大小，默认 10
hasMore   后面还有没有更多订单
loading   是否加载中
error     错误信息
```

加载更多：

```ts
const result = await queryUserOrderList({
  userId,
  lastId: this.lastId,
  pageSize: this.pageSize,
})

this.orders.push(...result.orderList)
this.hasMore = result.hasMore
this.lastId = result.lastId
```

大白话：

```text
订单不是一次全拿回来，而是一页一页往后翻。
lastId 就像书签，告诉后端：我上次看到这里了，下一页从这里继续。
```

---

## 7. 登录页：LoginView.vue 从二维码到 cookie

文件：

```text
group-buy-market-web/src/views/LoginView.vue
```

登录页有两种登录方式：

```text
微信二维码登录
浏览器指纹无感登录
```

### 7.1 页面打开时做什么

`onMounted` 里：

```ts
onMounted(async () => {
  await initLogin()
})
```

`initLogin` 做三件事：

```text
1. 生成浏览器指纹 visitorId。
2. 用 visitorId 请求后端生成微信二维码 ticket。
3. 开始每 3 秒轮询登录状态。
```

链路：

```text
打开 /login
 -> getVisitorId()
 -> weixinQrCodeTicketScene(visitorId)
 -> 后端 LoginController.weixin_qrcode_ticket_scene
 -> 返回 ticket
 -> 前端拼出二维码图片地址
 -> startPolling()
```

二维码地址：

```ts
https://mp.weixin.qq.com/cgi-bin/showqrcode?ticket=...
```

大白话：

```text
前端自己不生成二维码。
前端拿后端返回的 ticket，去微信官方地址展示二维码图片。
```

### 7.2 为什么要轮询

前端不知道用户什么时候扫码。

所以它每 3 秒问一次后端：

```ts
const token = await checkLoginScene(ticket.value, visitorId.value)
```

链路：

```text
前端每 3 秒请求 check_login_scene
 -> 后端检查这个 sceneStr 有没有被扫码绑定
 -> 如果没登录，返回空
 -> 如果登录成功，返回 token
 -> 前端 completeLogin(token)
```

大白话：

```text
二维码登录不是前端主动收到“你登录了”。
而是前端隔几秒问后端一次：这个二维码有人扫了吗？
```

### 7.3 登录成功后做什么

```ts
function completeLogin(token: string) {
  authStore.setLoginToken(token)
  const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
  router.replace(redirect)
}
```

大白话：

```text
登录成功后，把 token 写进 cookie。
然后跳回用户原本想去的页面。
如果没有 redirect，就回首页。
```

### 7.4 无感登录是干什么的

`stealthLogin` 会直接拿浏览器指纹当 token：

```ts
const token = visitorId.value || (await getVisitorId())
completeLogin(token)
```

大白话：

```text
这是本地开发和测试用的捷径。
不用真的扫码，直接用浏览器指纹模拟一个用户 ID。
```

生产环境不能这么随便。真实项目里，浏览器指纹只能辅助识别，不能当完整登录凭证。

---

## 8. 首页：HomeView.vue 怎么试算、展示、下单、跳支付宝

文件：

```text
group-buy-market-web/src/views/HomeView.vue
```

这是前端最重要的一页。

它负责：

```text
展示商品图
展示拼团价
展示优惠
展示拼团队伍
单独购买
开团购买
参团购买
跳转我的订单
```

### 8.1 首页打开后先试算

关键代码：

```ts
onMounted(async () => {
  if (authStore.userId) {
    await marketStore.loadMarketConfig(authStore.userId)
  }
})
```

链路：

```text
用户进入首页
 -> HomeView.vue
 -> marketStore.loadMarketConfig(userId)
 -> api/market.ts queryGroupBuyMarketConfig
 -> POST /api/v1/gbm/index/query_group_buy_market_config
 -> group-buy-market 的 MarketIndexController
 -> 后端试算
 -> 返回商品价格、队伍列表、统计信息
 -> HomeView 渲染页面
```

返回结果里最重要的是：

```text
goods.originalPrice     原价
goods.deductionPrice    优惠金额
goods.payPrice          拼团价
teamList                可参与队伍
teamStatistic           队伍统计
activityId              活动 ID
```

大白话：

```text
前端不自己算 100 变 80。
前端只告诉后端“我是谁、看哪个商品”。
真正的价格由后端根据活动、折扣、人群标签算出来。
```

### 8.2 为什么前端不算真实价格

因为前端不可信。

用户可以改 JS、抓包、改参数。如果前端说多少钱就多少钱，那用户把 80 改成 1，系统就乱了。

正确方式是：

```text
前端负责展示
后端负责定价
下单时后端还要再校验一次
```

所以试算只是：

```text
提前算给用户看
不创建订单
不占库存
不调支付宝
```

真正下单时，后端还会走锁单和订单创建逻辑。

### 8.3 队伍列表怎么展示

页面上：

```vue
<article v-for="team in teams" :key="team.teamId" class="team-card">
```

`teams` 来自：

```ts
const teams = computed(() => marketStore.config?.teamList ?? [])
```

每个队伍展示：

```text
用户 ID 脱敏
还差几人成团
倒计时
参与拼团按钮
```

还差几人：

```ts
Math.max(0, team.targetCount - team.lockCount)
```

大白话：

```text
targetCount 是目标人数，比如 2 人团。
lockCount 是当前锁定人数。
targetCount - lockCount 就是还差几个人。
```

### 8.4 单独购买怎么走

点击单独购买：

```ts
async function handleBuyAlone() {
  await submitPayOrder({
    productId: goods.value.goodsId,
    marketType: 0,
    fallbackPrice: goods.value.originalPrice,
  })
}
```

关键参数：

```text
marketType = 0
```

大白话：

```text
marketType=0 表示普通单买，不走拼团活动。
```

链路：

```text
点击单独购买
 -> handleBuyAlone
 -> submitPayOrder
 -> createPayOrder
 -> POST /api/v1/alipay/create_pay_order
 -> s-pay-mall-ddd 的 AliPayController.create_pay_order
 -> 后端创建商城支付单
 -> 返回支付宝表单 HTML
 -> 前端弹支付确认框
 -> 用户确认后提交支付宝表单
```

### 8.5 开团/参团怎么走

点击开团购买：

```ts
handleGroupPay(null)
```

点击参与某个团：

```ts
handleGroupPay(team.teamId)
```

核心代码：

```ts
await submitPayOrder({
  productId: goods.value.goodsId,
  teamId,
  activityId: marketStore.config.activityId,
  marketType: 1,
  fallbackPrice: goods.value.payPrice,
})
```

关键参数：

```text
marketType = 1
activityId = 当前拼团活动 ID
teamId = null 表示开新团
teamId = 某个队伍 ID 表示参团
```

大白话：

```text
marketType=1 表示拼团买。
teamId 为空，是自己开团。
teamId 不为空，是加入别人的团。
```

后端会先让商城服务调用拼团服务锁单：

```text
s-pay-mall-ddd AliPayController.create_pay_order
 -> OrderService.createOrder
 -> ProductPort
 -> group-buy-market MarketTradeController.lock_market_pay_order
```

锁单成功后，商城再创建支付单并返回支付宝表单。

### 8.6 支付宝为什么返回 HTML 表单

`createPayOrder` 返回的是 `payFormHtml`：

```ts
const payFormHtml = await createPayOrder(...)
```

前端会：

```ts
insertAlipayForm(payFormHtml)
paymentModal.amount = extractPayAmount(payFormHtml, params.fallbackPrice)
paymentModal.visible = true
```

用户点确认后：

```ts
submitInsertedAlipayForm()
```

大白话：

```text
支付宝电脑网站支付不是前端自己拼一个链接。
后端用支付宝 SDK 生成一段 HTML 表单。
前端把这段表单塞进页面，最后 submit 这个表单，浏览器就跳去支付宝。
```

`extractPayAmount` 只是为了弹窗展示金额：

```text
优先从支付宝表单里的 biz_content.total_amount 解析真实金额。
解析不到，再用 fallbackPrice。
```

这也是一个细节：弹窗金额只是展示，真实支付金额以后端支付宝表单为准。

---

## 9. 订单页：OrdersView.vue 怎么分页查订单、退单

文件：

```text
group-buy-market-web/src/views/OrdersView.vue
```

它负责：

```text
展示我的订单
加载更多
显示订单状态
申请退单
退单成功后刷新列表
```

### 9.1 进入页面先刷新订单

```ts
onMounted(async () => {
  if (authStore.userId) {
    await orderStore.refresh(authStore.userId)
  }
})
```

链路：

```text
进入 /orders
 -> OrdersView.vue
 -> orderStore.refresh(userId)
 -> orderStore.reset()
 -> orderStore.loadMore(userId)
 -> api/mall.ts queryUserOrderList
 -> POST /api/v1/alipay/query_user_order_list
 -> s-pay-mall-ddd AliPayController.query_user_order_list
 -> 后端查 pay_order
 -> 返回订单列表
 -> 前端渲染订单卡片
```

请求参数：

```ts
{
  userId,
  lastId,
  pageSize
}
```

返回结果：

```ts
{
  orderList,
  hasMore,
  lastId
}
```

### 9.2 lastId 游标分页是什么

传统分页是：

```text
pageNo=1&pageSize=10
pageNo=2&pageSize=10
```

这个项目用的是：

```text
lastId + pageSize
```

大白话：

```text
lastId 就像书签。
第一次查 lastId=null，拿第一页。
后端返回新的 lastId。
下一次把 lastId 带过去，后端从这个位置继续往后查。
```

好处：

```text
数据量大时比 pageNo 更稳定。
新订单插入时，不容易翻页重复或漏数据。
```

### 9.3 订单状态怎么展示

订单状态类型包括：

```text
CREATE        新创建
PAY_WAIT      等待支付
PAY_SUCCESS   支付成功
DEAL_DONE     交易完成
MARKET        已成团/营销完成
WAIT_REFUND   退款中
CLOSE         已关闭
```

页面通过：

```ts
statusText(order.status)
statusClass(order.status)
```

把后端状态转成文案和样式。

大白话：

```text
后端给的是状态码。
前端负责把状态码翻译成用户看得懂的文字。
```

### 9.4 退单怎么走

点击退单：

```ts
showRefundModal(order.orderId)
```

弹确认框后，点确认：

```ts
processRefund()
```

核心请求：

```ts
const result = await refundOrder({
  userId: authStore.userId,
  orderId: refundModal.orderId,
})
```

链路：

```text
点击申请退单
 -> OrdersView.vue processRefund
 -> api/mall.ts refundOrder
 -> POST /api/v1/alipay/refund_order
 -> s-pay-mall-ddd AliPayController.refund_order
 -> 商城调用拼团退单接口
 -> group-buy-market MarketTradeController.refund_market_pay_order
 -> 拼团按订单状态走退款策略
 -> 商城订单进入 CLOSE 或 WAIT_REFUND
 -> 前端刷新订单列表
```

### 9.5 为什么 WAIT_REFUND 和 CLOSE 禁用退单

代码：

```ts
function refundDisabled(status: OrderStatus): boolean {
  return status === 'CLOSE' || status === 'WAIT_REFUND'
}
```

大白话：

```text
CLOSE 已经关闭，没必要再退。
WAIT_REFUND 已经在退款中，不能重复点。
```

这只是前端体验层防重复。真正的防重复还要靠后端幂等校验，因为用户可以绕过前端直接调接口。

---

## 10. 主动查单页：PayCallbackTestView.vue 是支付回调补偿工具

文件：

```text
group-buy-market-web/src/views/PayCallbackTestView.vue
```

这个页面不是普通用户主流程，更像开发和测试工具。

它解决的问题是：

```text
用户支付宝已经支付了，但本地系统可能没收到支付宝异步回调。
这时候可以输入 outTradeNo，主动问支付宝这笔订单到底支付成功没有。
```

核心代码：

```ts
const data = await activePayNotify(outTradeNo.value)
```

链路：

```text
输入 outTradeNo
 -> 点击 Run Callback Test
 -> api/mall.ts activePayNotify
 -> POST /api/v1/alipay/active_pay_notify
 -> s-pay-mall-ddd AliPayController.active_pay_notify
 -> 后端主动查支付宝交易状态
 -> 如果交易成功，推进本地订单支付成功
 -> 页面显示结果
```

大白话：

```text
支付宝没主动告诉我“钱到了”，我就拿订单号主动去问支付宝一次。
```

为什么要有这个页面？

因为支付系统里异步回调可能失败：

```text
本地服务没启动
网络抖动
回调地址不可达
验签失败
日志没看清
```

主动查单就是兜底手段。

---

## 11. 工具层：这些小工具分别干什么

### 11.1 cookie.ts：读写 loginToken

文件：

```text
src/utils/cookie.ts
```

方法：

```text
getCookie(name)
setCookie(name, value, days)
deleteCookie(name)
```

大白话：

```text
登录成功后，把 loginToken 写进浏览器 cookie。
后面刷新页面或重新进来，就还能知道当前用户是谁。
```

### 11.2 fingerprint.ts：生成浏览器指纹

文件：

```text
src/utils/fingerprint.ts
```

它动态加载：

```text
public/vendor/fingerprintjs-v4.js
```

然后拿：

```ts
result.visitorId
```

大白话：

```text
浏览器指纹就是给当前浏览器算一个相对稳定的 ID。
这个项目里用它做 sceneStr，也用来做无感登录测试。
```

延伸知识点：

浏览器指纹不是绝对可靠的身份认证。它会变，也可能被伪造。真实系统里它更适合做风控辅助，不适合单独当登录凭证。

### 11.3 payment.ts：处理支付宝表单

文件：

```text
src/utils/payment.ts
```

它做四件事：

```text
extractPayAmount
  从支付宝表单里解析 total_amount，用来展示支付确认金额。

insertAlipayForm
  把后端返回的支付宝 HTML 表单插入页面。

submitInsertedAlipayForm
  找到插入的表单并 submit，跳转支付宝。

clearInsertedAlipayForm
  清理旧表单，避免重复插入。
```

大白话：

```text
后端给的是支付宝表单。
payment.ts 负责把表单藏到页面里，用户确认后提交它。
```

### 11.4 format.ts：格式化展示

文件：

```text
src/utils/format.ts
```

它负责：

```text
formatAmount          金额保留两位小数
formatIntegerAmount   金额取整数展示
obfuscateUserId       用户 ID 脱敏
formatDateTime        时间格式化
statusText            订单状态转中文文案
```

大白话：

```text
后端给的是原始数据。
format.ts 负责把数据变成用户看得懂、页面看起来舒服的样子。
```

### 11.5 countdown.ts：倒计时工具

文件：

```text
src/utils/countdown.ts
```

它负责：

```text
parseCountdown("01:20:30")
  把字符串转成秒数。

formatCountdown(totalSeconds)
  把秒数转回 01:20:30。
```

配合 `CountdownText.vue`，页面就能显示拼团队伍剩余时间。

---

## 12. 公共组件：页面里的可复用小零件

### 12.1 AppNotice.vue

作用：

```text
展示错误、成功、提示信息。
```

比如首页加载失败、订单退单失败、退单成功，都可以用它显示。

### 12.2 CountdownText.vue

作用：

```text
显示拼团队伍倒计时。
```

它背后用 `countdown.ts` 解析和格式化时间。

### 12.3 PaymentConfirmModal.vue

作用：

```text
支付前弹确认框。
```

为什么要弹？

```text
前端拿到支付宝表单后，不是立刻跳走。
先让用户看到金额，再确认是否去支付。
```

---

## 13. 前后端接口对照表

这张表最适合复习。

| 前端页面/动作 | 前端方法 | 后端接口 | 后端服务 |
| --- | --- | --- | --- |
| 登录页生成二维码 | `weixinQrCodeTicketScene` | `/api/v1/login/weixin_qrcode_ticket_scene` | `s-pay-mall-ddd` |
| 登录页轮询登录 | `checkLoginScene` | `/api/v1/login/check_login_scene` | `s-pay-mall-ddd` |
| 首页加载拼团配置 | `queryGroupBuyMarketConfig` | `/api/v1/gbm/index/query_group_buy_market_config` | `group-buy-market` |
| 单独购买/拼团购买 | `createPayOrder` | `/api/v1/alipay/create_pay_order` | `s-pay-mall-ddd` |
| 我的订单列表 | `queryUserOrderList` | `/api/v1/alipay/query_user_order_list` | `s-pay-mall-ddd` |
| 申请退单 | `refundOrder` | `/api/v1/alipay/refund_order` | `s-pay-mall-ddd` |
| 拼团退单逆向 | 商城后端调用 | `/api/v1/gbm/trade/refund_market_pay_order` | `group-buy-market` |
| 主动支付回查 | `activePayNotify` | `/api/v1/alipay/active_pay_notify` | `s-pay-mall-ddd` |

大白话：

```text
拼团价格、队伍列表，找 group-buy-market。
登录、支付、订单、退款，找 s-pay-mall-ddd。
```

---

## 14. 一条完整用户链路：从登录到退款

把所有东西串起来就是这样：

```text
1. 用户打开前端
   -> main.ts 启动 Vue
   -> router 检查有没有 loginToken

2. 没登录，进入 /login
   -> LoginView 生成浏览器指纹
   -> 请求微信二维码 ticket
   -> 轮询 check_login_scene
   -> 登录成功写 cookie

3. 进入首页 /
   -> HomeView onMounted
   -> marketStore.loadMarketConfig
   -> query_group_buy_market_config
   -> 后端试算返回拼团价、队伍、统计
   -> 前端展示商品和拼团队伍

4. 用户点击单独购买
   -> marketType=0
   -> create_pay_order
   -> 后端创建普通支付单
   -> 返回支付宝表单
   -> 前端确认后 submit 表单

5. 用户点击开团/参团
   -> marketType=1
   -> teamId 为空表示开团，不为空表示参团
   -> create_pay_order
   -> 商城后端调用拼团服务锁单
   -> 锁单成功后创建支付宝支付单
   -> 返回支付宝表单

6. 支付完成
   -> 支付宝回调商城
   -> 商城更新订单支付状态
   -> 商城通知拼团结算
   -> 拼团完成后通知商城成团结果

7. 用户打开 /orders
   -> orderStore.refresh
   -> query_user_order_list
   -> 前端展示订单卡片

8. 用户申请退单
   -> refund_order
   -> 商城调用拼团退单
   -> 未支付直接关闭，已支付进入退款链路
   -> 订单状态刷新为 CLOSE 或 WAIT_REFUND

9. 如果支付回调漏了
   -> 打开 /pay-callback-test
   -> 输入 outTradeNo
   -> active_pay_notify
   -> 后端主动查支付宝并补偿订单状态
```

---

## 15. 这套前端设计有哪些值得学

### 15.1 页面不直接碰复杂请求细节

页面调用：

```text
store 或 api 方法
```

而不是到处写 axios。

好处：

```text
请求路径集中
错误处理集中
token 处理集中
页面代码更像业务流程
```

### 15.2 前端只展示价格，价格以后端为准

首页展示的 `payPrice` 来自拼团服务试算。

下单时最终支付金额来自商城后端生成的支付宝表单。

大白话：

```text
前端是屏幕，不是账房。
账怎么算，必须后端说了算。
```

### 15.3 按两个后端服务拆 API

```text
mall.ts
  商城服务接口

market.ts
  拼团服务接口
```

这比把所有接口都塞进一个 `api.ts` 更清楚。

### 15.4 Store 按业务域拆

```text
auth
  登录域

market
  拼团首页域

orders
  订单域
```

大白话：

```text
谁的数据谁管，不要所有状态都挤在一个地方。
```

### 15.5 支付表单要先清理再插入

`insertAlipayForm` 会先清理旧表单：

```ts
document.querySelectorAll('[data-alipay-form-container="true"]').forEach((element) => element.remove())
```

再插入新表单。

为什么？

```text
防止用户连续点购买时，页面里残留多个支付宝表单。
```

这个细节很实用。

---

## 16. 面试怎么讲这个前端

可以这样说：

```text
这个前端是一个 Vue3 + Vite + TypeScript 项目，主要承接拼团商城的用户操作入口。
整体结构按 main.ts、router、views、stores、api、utils 分层。

router 负责登录守卫，Pinia 负责保存登录态、首页试算结果和订单分页数据。
api/http.ts 封装了两个 Axios 客户端：mallHttp 打商城服务，marketHttp 打拼团服务，并统一处理 loginToken、响应拆包和登录失效。

业务上，LoginView 负责二维码登录和无感登录；HomeView 负责首页试算、商品展示、单买/拼团下单和支付宝表单提交；OrdersView 负责订单分页查询和退单；PayCallbackTestView 负责主动查支付宝支付状态，补偿异步回调失败。

它的核心思想是：前端只负责展示和发起动作，真实价格、订单状态、退款状态都以后端为准。
```

---

## 17. 学习路线建议

第一遍，只看页面怎么走：

```text
LoginView
 -> HomeView
 -> OrdersView
 -> PayCallbackTestView
```

第二遍，看页面怎么调 Store：

```text
authStore
marketStore
orderStore
```

第三遍，看 Store 怎么调 API：

```text
api/mall.ts
api/market.ts
```

第四遍，看 API 怎么连后端：

```text
mallHttp
marketHttp
Vite proxy
后端 Controller
```

第五遍，看工具层细节：

```text
cookie
fingerprint
payment
format
countdown
```

这样学不会散。

一句话总结：

```text
group-buy-market-web 是整个拼团交易系统的前端入口。
它不是负责算账的人，而是负责把用户动作翻译成后端请求，再把后端结果展示出来。
```
