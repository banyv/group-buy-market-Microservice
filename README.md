# 团购交易市场 + 支付商城 微服务项目详解

> **用大白话说：** 这篇文章带你从头到尾看懂一个"拼团+支付"项目是怎么跑起来的。想象你在拼多多上看到一个商品——"原价100，2人团只要80"。从你点开页面看到这个价格，到你参团、付钱、拼成、收到通知，中间代码发生了什么事？这篇文章就把这条线串起来，每个环节看了什么数据、调了什么接口、写了什么表，全部讲清楚。

---

## 一、项目全景：两个微服务各干什么

### 1.1 两个微服务的关系图（一张图看懂）

**先用一句话建立直觉：** 两个微服务，一个管"卖东西"，一个管"拼团规则"。他俩分家过日子，有事通过 HTTP 打电话或者 RabbitMQ 发消息。

```
用户浏览器
    │
    ├── 8080（s-pay-mall-ddd，即"支付商城"）
    │       「店铺前台」：商品浏览、微信登录、支付宝付钱、收货
    │
    └── 8091（group-buy-market，即"团购交易市场"）
            「团购引擎」：算价格、占坑位、收团款、发通知
            两服务之间：HTTP（像打电话） + RabbitMQ（像发短信）
```

**用一个生活类比理解这两个服务：**

把支付商城想象成**奶茶店的门面**——你走进去看到菜单（商品浏览）、扫码点单（微信登录/支付宝支付）、等叫号取茶（订单+发货）。

把团购市场想象成**总部的"拼单规则引擎"**——"第二杯半价？满3人减10元？这个优惠这个店能不能用？"总部算好价格告诉门店，门店只管收钱出茶。总部还要追踪"这个拼单团还差几个人？满了没？满了通知门店。"

两个服务分开的好处：**换一个营销玩法（秒杀、预售），只需要换总部引擎，门店不用改；开一家新店，接同一个总部就行。**

### 1.2 项目分层架构（DDD六边形架构）

两个微服务都采用同样的六层结构。**用盖楼来比喻**——每一层只管自己这一层的事，不能往上倒着依赖：

```
┌──────────────────────────────────────────────────────┐
│  trigger (入口层)     Controller / Job / Listener     │  ← 大门：谁来访问、怎么进来
│  api (接口契约)       DTO / 接口 / Response           │  ← 合同：说好传什么格式
│  domain (领域层)       Service / Entity / Repository接口│  ← 大脑：真正的业务规则
│  infrastructure (基础层) Repository实现 / Mapper / MQ │  ← 手脚：干活（查库、发消息）
│  types (公共类型)     框架设计 / 枚举 / 异常           │  ← 工具箱：所有人共用
│  app (启动层)         Application / Config            │  ← 地基：通电通水
└──────────────────────────────────────────────────────┘
```

**为什么要这么分层？一句话：改数据库不影响业务代码，改业务代码不影响接口。**

具体说——domain 层只定义"我需要一个查活动的方法"，不写 SQL；infrastructure 层实现这个方法，写具体的 SQL。哪天数据库从 MySQL 换 MongoDB，只改 infrastructure 就行，domain 一行不动。

### 1.3 支付商城的 DDD 分层

支付商城同样六层，但内部按**业务功能**划分了三个"隔间"（子域）：

```
domain 内部：
  ├── auth（登录包） — 微信扫码、验证身份
  ├── goods（发货包） — 发货处理
  └── order（订单包） — 下单、支付
```

**为什么这么分？** 登录、订单、发货这三个东西改动频率不一样——改登录逻辑的时候不应该碰订单代码，改发货流程的时候不应该碰支付代码。**物理隔开，脑子清楚。**

---

## 二、完整数据流：从用户下单到商城收到成团通知

**先看一条完整的"故事线"：**

想象你在拼团App上看到某个商品"原价100，2人团只要80"。你点"参团"→付80块→另一个人也付了80块→团成了→系统通知你俩。这中间发生了什么？

```
【步骤1】打开商品页 →  系统算出"原价100，参团只要80"  ← 这叫「试算」
【步骤2】点"参团"   →  系统帮你"占个坑"，不让团满了你还付钱 ← 这叫「锁单」
【步骤3】付钱成功    →  系统把"占坑"变成"正式成交"       ← 这叫「结算」
【步骤4】最后一人付钱 →  团终于满了！                     ← 这叫「成团」
【步骤5】把"团成了"的消息发到消息队列上                   ← 这叫「异步通知」
【步骤6】商城收到消息 → 订单变"已结算" → 触发发货          ← 这叫「消费结算」
```

下面把这6步的代码文件一个一个串起来。

---

## 步骤1：商品首页——试算团购价格

### 触发入口

用户打开页面 → 前端调接口 `POST /api/v1/gbm/index/query_group_buy_market_config`

**文件：** [MarketIndexController.java]

请求参数（[GoodsMarketRequestDTO]）包含：
- `userId`：谁在查看
- `source/channel`：从哪个渠道进来的
- `goodsId`：看的是哪个商品

Controller 做了三件事：
1. 调用 `indexGroupBuyMarketService.indexMarketTrial()` — 试算价格
2. 调用 `indexGroupBuyMarketService.queryInProgressUserGroupBuyOrderDetailList()` — 查队伍（我自己的 + 别人可加入的）
3. 调用 `indexGroupBuyMarketService.queryTeamStatisticByActivityId()` — 查活动统计（总队伍数、已成团数等）

最后把三部分数据组装成 [GoodsMarketResponseDTO] 返回。

### 试算核心：策略树

**先用人话解释什么是"策略树"：**

假设你要做一个"算价格"的功能，最简单的写法：

```java
// 最笨的写法（真实项目绝不这么写！）
if (有活动) {
    查活动配置;
    if (是直减) 价格 = 原价 - 20;
    if (是满减) 价格 = 原价 - 满减金额;
    if (是折扣) 价格 = 原价 * 0.85;
} else {
    返回原价;
}
if (有人群限制) {
    查这个用户在不在人群里;
}
... 越写越多，if/else 几十层，屎山代码!
```

策略树就是把每一个"判断和计算步骤"拆成一个独立的"工位（节点）"，数据像流水线一样经过每个工位。**5个工位串在一起，每个只做自己最擅长的一件事：**

```
请求进来 → [门卫检查] → [分发台] → [算钱] → [查人群] → [打包输出]
              │                          │
              └── 参数不对？直接踢出       └── 数据不全？走错误通道
```

**代码入口（只有一行）：**

**文件：** [IndexGroupBuyMarketServiceImpl.java]

```java
StrategyHandler strategyHandler = defaultActivityStrategyFactory.strategyHandler();
return strategyHandler.apply(marketProductEntity, new DynamicContext());
```

工厂交出第一个节点（RootNode），然后 `apply()` 像击鼓传花一样一个节点接一个节点执行。

#### 策略树的骨架（三个核心抽象）

| 类 | 一句话理解 |
|---|---|
| [StrategyHandler.java] | 接口——"每个工位必须有 `apply()` 方法" |
| [AbstractMultiThreadStrategyRouter.java] | 模板——"先并行准备数据 → 再干活 → 再决定交给谁" |
| [StrategyMapper.java] | 路由——"老板，下一棒给谁？" |

**AbstractMultiThreadStrategyRouter 的执行步骤：**
1. `multiThread()` — 派出多线程并行查数据（"几个快递员同时去仓库取货"）
2. `doApply()` — 用取回来的数据做计算（"拆包裹，开始干活"）
3. `get()` — 决定下一个节点是谁（"这零件下一步该送给哪个工位？"）
4. `next.apply()` — 把活传给下家（"喂，轮到你了"）

#### 策略树具体节点（5个节点串联）

**工厂入口：** [DefaultActivityStrategyFactory.java]

通过构造函数注入 `RootNode`，`strategyHandler()` 直接返回 RootNode 作为链的起点。

**抽象支撑类：** [AbstractGroupBuyMarketSupport.java]
- 继承了 `AbstractMultiThreadStrategyRouter`，把三个泛型具体化为 `MarketProductEntity`（入参）、`DynamicContext`（上下文）、`TrialBalanceEntity`（结果）
- 注入了 `IActivityRepository`，让所有节点都能查数据库/Redis
- `timeout = 500` 分钟（注意不是毫秒！），是线程池获取结果的超时

---

**节点1：RootNode — 门卫**

**文件：** [RootNode.java]

做的事：
- 校验 userId、goodsId、source、channel 不为空
- 不通过就抛异常，通过就交给下一个节点

`get()` 方法返回 `switchNode`（恒定路由到 SwitchNode）

---

**节点2：SwitchNode — 分发台**

**文件：** [SwitchNode.java]

本身不做业务，只是把链路导向 `MarketNode`。设计意义：如果以后有多种价格计算方式（比如秒杀试算、预售试算），可以在这里根据条件分发到不同节点。

---

**节点3：MarketNode — 真正算钱的地方（最核心节点）**

**文件：** [MarketNode.java]

这是整个项目最重要的节点，它决定了"这个用户买这个商品到底要多少钱"。分三步走：

---

**第一步：并行查数据（两条线程同时出发，互不等）**

```
线程1（查活动+折扣）：
  sc_sku_activity 表 ──→ 用 source+channel+goodsId 找到 activityId
       │
       └──→ group_buy_activity 表 ──→ 拿到活动配置（目标人数、有效期等）
       └──→ group_buy_discount 表 ──→ 拿到折扣规则（直减/满减/折扣/N元购）

线程2（查商品）：
  sku 表 ──→ 用 goodsId 查到 商品名称 + 原价
```

**为什么用多线程？** 两个查询互不依赖，同时出发比串行快一倍。用户打开页面等结果，当然是越快越好。

**一个关键认知（经常有人看懵）：** 活动ID不是前端直接传过来的！是通过 `source + channel + goodsId` 在 `sc_sku_activity` 映射表里查出来的。这意味着**同一个商品，从"限时秒杀"频道进来的活动，和从"新用户专享"频道进来的活动，可能是不同的。**前端传了 activityId 也会被映射表覆盖。

---

**第二步：挑选折扣计算器**

```java
// 其实就是"按名字找Bean"
IDiscountCalculateService calculator = discountCalculateServiceMap.get("ZJ");
// discountCalculateServiceMap 里面存了：
//   "ZJ" → ZJCalculateService   (直减)
//   "MJ" → MJCalculateService   (满减)
//   "ZK" → ZKCalculateService   (折扣)
//   "NC" → NCalculateService    (N元购)
```

这就是**策略模式**——四种优惠算法各自独立。以后加"买二赠一"，只需要新增一个 `@Service("MZ")` Bean，**不用改任何已有代码**。

---

**第三步：执行计算 — 四种折扣算法**

| 折扣类型 | Bean名 | 算法 | 通俗举例 |
|---------|--------|------|---------|
| 直减 | `@Service("ZJ")` | 原价 - 表达式值 | "立减20元" → 100-20=80 |
| 满减 | `@Service("MJ")` | 原价≥门槛则 原价 - 减额 | "满100减20" → 120≥100 → 120-20=100 |
| 折扣 | `@Service("ZK")` | 原价 × 折扣率 | "打85折" → 100×0.85=85 |
| N元购 | `@Service("NC")` | 直接返回固定价格 | "9.9元购" → 一律9.9 |

**还有一个隐藏逻辑——人群标签折扣：**

[AbstractDiscountCalculateService.java] 在执行计算前会先检查：这个折扣是不是限定人群的（`discountType == TAG`）？如果是，就去 Redis BitSet 查这个用户在不在人群里——不在？直接返回原价，不给优惠。

---

计算完成后，`get()` 方法做判断：活动、商品、折扣都拿到了 → 进入 TagNode（查人群可见）；任一缺失 → 进入 ErrorNode（报错）。

---

**节点4：TagNode — 人群门禁**

**文件：** [TagNode.java]

**干什么的：** 不是算出优惠价格就完了——这个活动你可能根本没资格参加！TagNode 就是在最后一步拦住"不该看到这个价格的人"。

逻辑很简单：
1. 活动有没有配置人群标签（`tagId`）？
2. 没有 → 所有人都能看到、都能下单
3. 有 → 去 Redis BitSet 里查，这个用户在不在名单里？
4. 在 → 能看、能下单；不在 → **页面可以展示但"参团"按钮灰掉**

设置了两个标志：
- `visible`（能不能看到团购价）— 不在人群里就显示原价
- `enable`（能不能下单）— 不在人群里就禁止参团

**Redis BitSet 是啥（用人话解释）：**

假设你有1亿用户，你要标记其中500万人"有资格参加本次优惠"。如果存数据库表 `WHERE user_id IN (...)`，500万条查询慢死。BitSet 的做法是：

```
把用户编号 0000~9999 映射到一个位数组：
用户0003 → 第3位 = 1  （在人群里）
用户0007 → 第7位 = 0  （不在人群里）

查的时候只做一步：bitSet.get(userIndex)  ← O(1)，一亿人也只要12MB
```

就像图书馆进门刷卡——"滴"一声就知道你是不是会员，不用翻名册。

用到的实现：
- [RedissonService.java] — Redisson 封装
- [IRedisService.java] — Redis 操作接口

---

**节点5：EndNode — 装箱打包**

**文件：** [EndNode.java]

前面所有节点计算的结果都在 `DynamicContext`（一个"临时草稿本"）里散落着。EndNode 把它们整理成一个完整的 [TrialBalanceEntity]（"最终报价单"）：

- 商品ID、商品名
- 原价、优惠金额、实付金额
- 活动起止时间、目标人数
- 能不能看、能不能下单
- 一份完整的活动+折扣快照（后面锁单结算还要用）

---

**兜底节点：ErrorNode**

**文件：** [ErrorNode.java]

前面任一环节失败（活动查不到、SKU不存在），数据就会流转到这里。抛 `AppException`，错误码 E0002，直接返回"无拼团营销配置"给前端。

---

### 查队伍和统计数据

回到 Controller，试算完拿到 `activityId` 后：
- `queryInProgressUserGroupBuyOrderDetailList(activityId, userId, 1, 2)` — 查"我的队伍"1个（ownerList）和"随机推荐队伍"2个（randomList），随机队伍先查2倍数量再 shuffle 取前N个。
- `queryTeamStatisticByActivityId(activityId)` — 查该活动下总队伍数、已成团数、总参与人数。

这些查询最终落在：
- [ActivityRepository.java] — 领域层接口 [IActivityRepository] 的实现
- 对应 Mapper XML：[group_buy_order_mapper.xml]、[group_buy_order_list_mapper.xml]

---

## 步骤2：锁单——用户点"参团"占坑

### 为什么叫"锁单"不叫"下单"？

你点"参团"的时候还没付钱。但如果系统不做任何锁定，可能出现：3人团，第3个人也点了参团，结果4个人都付了钱——超卖了。

所以**先占坑，后付钱**。锁单就是"先给你占个位置"，锁成功了再跳转支付宝。

### 触发入口

用户在前端点"立即参团" → 商城服务调团购服务的锁单接口。

**商城侧入口：** [AliPayController.java]（`create_pay_order` 接口）

**团购侧入口：** [MarketTradeController.java]（`lock_market_pay_order` 接口）

请求参数：[LockMarketPayOrderRequestDTO] 包含：
- `userId` — 谁要参团
- `source/channel` — 从哪个渠道来的
- `goodsId` / `activityId` — 哪个商品、哪个活动
- `teamId` — 加入哪个团（**为空 = 自己开新团**；不为空 = 加入别人的团）
- `outTradeNo` — **幂等键**（同一个单号重复请求，不会锁两次）
- `notifyConfigVO` — 成团后怎么通知（HTTP回调 or MQ消息）

### 商城侧如何发起锁单

**文件：** [AbstractOrderService.java]

但在深入代码之前，先看一组关键的配置文件——支付商城的 `application-dev.yml` 中 `app.config.group-buy-market` 段：

```yaml
app:
  config:
    group-buy-market:
      api-url: http://127.0.0.1:8091/         # 团购服务地址
      source: s01                              # 来源标识
      chanel: c01                              # 渠道标识
      notify-url: http://127.0.0.1:8080/api/v1/alipay/group_buy_notify  # 成团回调地址
```

这三个值注入到 [ProductPort.java] 的 `@Value` 字段中：
- `source` / `chanel` → 拼装进锁单/结算请求中，标识来自哪个商城的哪个渠道
- `api-url` → Retrofit2 的 baseUrl，[Retrofit2Config.java] 创建 `IGroupBuyMarketService` 代理时使用
- `notify-url` → 成团后 HTTP 回调的目标地址（当前代码中实际被 `setNotifyMQ()` 覆盖，走MQ通知）

`createOrder()` 方法做了完整的下单流程：
1. 查是否有未支付订单（防止重复下单）
2. 查询商品信息（通过 [ProductPort]）
3. 先创建本地订单 → `doSaveOrder()`
4. 如果是拼团类型（`MarketTypeVO.GROUP_BUY_MARKET`），调 `lockMarketPayOrder()` 向团购服务锁单
5. 拿到锁单结果（优惠后的价格），创建支付宝预支付订单

**文件：** [ProductPort.java]

`lockMarketPayOrder()` 方法通过 Retrofit 发 HTTP POST 到 `http://127.0.0.1:8091/api/v1/gbm/trade/lock_market_pay_order`。

Retrofit接口定义：[IGroupBuyMarketService.java]。

`setNotifyMQ()` 把通知方式设为 MQ，这样成团后不会调HTTP，而是发 RabbitMQ。

### 团购侧锁单逻辑

**文件：** [MarketTradeController.java] 的 `lockMarketPayOrder()` 方法：

```
1. 参数校验
2. 查 outTradeNo 是否已有锁单记录 → 有就直接返回（幂等）
3. 如果有 teamId，查队伍是否已满 → 满了就拒绝
4. 重新走一次试算（不信前端价格，后端自己算）
5. 检查试算结果：人群可见/可下单
6. 调用 tradeOrderService.lockMarketPayOrder() → 真正写库
```

**锁单领域服务：** [TradeLockOrderService.java]

```java
// 1. 先跑责任链校验
tradeLockRuleFilterBackEntity = tradeRuleFilter.apply(...)

// 2. 组装聚合对象
GroupBuyOrderAggregate groupBuyOrderAggregate = GroupBuyOrderAggregate.builder()
    .userEntity(userEntity)
    .payActivityEntity(payActivityEntity)  // 活动信息
    .payDiscountEntity(payDiscountEntity)  // 折扣+商品信息
    .userTakeOrderCount(userTakeOrderCount) // 用户已参与次数
    .build();

// 3. 交给仓储落库
return repository.lockMarketPayOrder(groupBuyOrderAggregate);
```

**聚合对象：** [GroupBuyOrderAggregate.java]
- 包含用户、活动、折扣、用户已参与次数四个子实体
- "聚合"意味着这些必须作为一个整体一起操作

### 锁单责任链（两道安检）

**先解释"责任链"是什么（用机场安检打比方）：**

你去机场：①查身份证 → ②过安检门 → ③查登机牌。每道关卡独立，任何一道不通过就直接拦下，通过了才到下一道。这就是责任链。

锁单也设了两道"安检"：

```
请求进来 → [第1关: 活动还开着吗？] → [第2关: 你买太多次了吧？] → 通过！可以锁单
                │                            │
                └── 关了/过期？拒绝           └── 超限购？拒绝
```

**责任链框架（3个文件）：**
- [ILogicHandler.java] — 接口，"每个安检员必须实现 `apply()`"
- [BusinessLinkedList.java] — 链表，"按顺序叫安检员检查，谁拦了就停"
- [LinkArmory.java] — 装配器，"把安检员串成一条线"

**装配代码：** [TradeLockRuleFilterFactory.java]

```java
@Bean("tradeRuleFilter")
public BusinessLinkedList tradeRuleFilter(...) {
    // 先过活动安检，再过限购安检
    new LinkArmory("交易规则过滤链", activityUsabilityRuleFilter, userTakeLimitRuleFilter);
}
```

---

**第1关：活动安检 [ActivityUsabilityRuleFilter.java]**

问两个问题：
1. 活动还在生效吗？（status == 生效）
2. 当前时间在活动窗口内吗？（startTime ≤ now ≤ endTime）

通过 → 把活动信息放进"通行证"（DynamicContext），传给下一关

---

**第2关：限购安检 [UserTakeLimitRuleFilter.java]**

问一个问题：
- 你在这个活动上买了几次了？≥ 每人限额？→ 拒绝

```java
// 查用户已参与次数
int count = repository.queryOrderCountByActivityId(activityId, userId);
if (count >= limitCount) throw new AppException("超限购");
// 通过则把参与次数写在通行证上，后面写库要用
```

**为什么两道安检放在责任链里而不是写在一个方法里？** 因为以后可能要加第三道"风控安检"（你的账户是否异常？），直接新写一个 Filter，装配进链里就行，不用改已有代码。

### 锁单数据库操作（最关键的事务）

**文件：** [TradeRepository.java] 的 `lockMarketPayOrder()` 方法

整个操作在 `@Transactional` 事务保护下，要么全成功，要么全回滚。**核心要解决两个问题：①别让四人进三人团 ②别让同一个人参两次。**

```
第一步：判断是开新团还是加入已有团
┌─────────────────────────────────────────────────────┐
│ if (teamId 为空) {                                  │
│     // 开新团                                       │
│     teamId = 随机8位数字                              │
│     INSERT INTO group_buy_order (                   │
│         teamId, activityId, targetCount,             │
│         lockCount=1, validEndTime=now+有效分钟数     │
│     )                                               │
│ } else {                                            │
│     // 加入已有团 —— 这里是防超卖的关键！              │
│     UPDATE group_buy_order                          │
│     SET lock_count = lock_count + 1                 │
│     WHERE team_id = #{teamId}                       │
│       AND lock_count < target_count  ← 这一行值万金!  │
│                                                     │
│     // 如果更新影响行数 != 1 → 团满了，抛异常         │
│ }                                                   │
└─────────────────────────────────────────────────────┘

第二步：无论如何，插一条子单（个人的参团记录）
┌─────────────────────────────────────────────────────┐
│ orderId = 随机12位数字                                │
│ bizId = "activityId_userId_第几次参团"               │
│        ↑ 这是唯一索引，重复插入会报 DuplicateKey      │
│ INSERT INTO group_buy_order_list (                  │
│     userId, teamId, orderId,                        │
│     status=0(创建), outTradeNo, bizId               │
│ )                                                   │
└─────────────────────────────────────────────────────┘
```

**两个防超卖的杀手锏（面试必问）：**

| 防什么 | 怎么防 | SQL 关键点 |
|--------|--------|-----------|
| 防满团超卖 | 条件更新 | `WHERE lock_count < target_count` — 利用数据库行锁，第四个人来更新时影响行数=0，直接报错 |
| 防重复参团 | 唯一索引 | `bizId = activityId_userId_次数` — 同一个人同一个活动只能有唯一bizId，插重复就报唯一索引冲突 |

**为什么分主表和子表？**
- 主表 `group_buy_order` 管"这个团还有几个空位"，频繁更新 `lock_count`
- 子表 `group_buy_order_list` 管"这个人在这个团里的订单详情"，插入后基本只读不改
- 拆开的好处：主表更新时只锁主表那一行，不影响其他团的子表操作，并发能力更强

---

## 步骤3：结算——支付成功后推进拼团

### 先理解"锁单"和"结算"的关系

锁单 = 占坑（"我要参团，帮我留个位置"）
结算 = 买单（"我付完钱了，把我从'占坑'变成'正式团员'"）

### 触发入口

用户支付宝付完钱 → 支付宝异步通知商城 → 商城验签后发起结算。

**文件：** [AliPayController.java] 的 `payNotify()` 方法：

```
支付宝POST回调 → /api/v1/alipay/alipay_notify_url
  ↓
验签（RSA256 非对称加密）— 防止伪造回调
  ↓
验签通过 → orderService.changeOrderPaySuccess(tradeNo, payTime)
```

**为什么用异步通知而不用前端回调？** 用户在支付宝付完钱可能直接关掉页面，前端回调不可靠。支付宝的服务器端异步通知是"官方的、可信的、重试的"。

**文件：** [OrderService.java] 的 `changeOrderPaySuccess()`：

```java
if (是拼团订单) {
    repository.changeMarketOrderPaySuccess(orderId);     // ①商城侧订单变"已支付"
    port.settlementMarketPayOrder(userId, orderId, payTime); // ②通知团购侧结算
} else {
    repository.changeOrderPaySuccess(orderId, payTime);  // 普通订单直接完成
}
```

商城通过 Retrofit 调团购服务的结算接口。

### 团购侧结算

**入口：** [MarketTradeController.java] 的 `settlementMarketPayOrder()` 方法

参数：[SettlementMarketPayOrderRequestDTO]
- userId、source、channel、outTradeNo、outTradeTime（支付时间）

调用 `tradeSettlementOrderService.settlementMarketPayOrder()`。

### 结算领域服务

**文件：** [TradeSettlementOrderService.java]

```java
// 1. 跑结算责任链（4个过滤器）
TradeSettlementRuleFilterBackEntity back = tradeSettlementRuleFilter.apply(...);

// 2. 构建结算聚合
GroupBuyTeamSettlementAggregate agg = GroupBuyTeamSettlementAggregate.builder()
    .userEntity(...)
    .groupBuyTeamEntity(...)   // 团队信息从责任链拿
    .tradePaySuccessEntity(...)
    .build();

// 3. 事务写库
boolean isNotify = repository.settlementMarketPayOrder(agg);

// 4. 如果正好成团，立即发通知
if (isNotify) {
    execSettlementNotifyJob(teamId);
}
```

**结算聚合：** [GroupBuyTeamSettlementAggregate.java]

### 结算责任链（四道安检——和锁单的不同安检）

锁单有2道安检，结算有4道。**为什么不同？** 锁单关心"你能不能参团"（活动规则），结算关心"你付的钱是否有效"（支付时点）。

```
请求进来 → [黑名单?] → [有订单?] → [没超时?] → [收口数据]
              │            │           │
              └── 封了      └── 退单了   └── 团过期了
```

### 结算数据库操作

**文件：** [TradeRepository.java] 的 `settlementMarketPayOrder()` 方法

```sql
-- 1. 更新子单状态为"已完成"
UPDATE group_buy_order_list SET status = 1, out_trade_time = #{outTradeTime}
WHERE out_trade_no = #{outTradeNo} AND user_id = #{userId}

-- 2. 增加团队完成人数
UPDATE group_buy_order SET complete_count = complete_count + 1
WHERE team_id = #{teamId} AND complete_count < target_count

-- 3. 如果这是最后一人（targetCount - completeCount == 1）
--    则把团状态改为"已完成"
UPDATE group_buy_order SET status = 1 WHERE team_id = #{teamId} AND status = 0

--    并插入通知任务
INSERT INTO notify_task (activity_id, team_id, notify_url, notify_status=0, ...)
```

**关键点：** 只有**最后一个人**支付，才算拼团成功。拼团成功后才插入 `notify_task`，方法返回 `true` 触发通知。

---

## 步骤4：成团通知——告诉外界"这个团成了"

### 通知的两种方式

结算服务拿到 `isNotify = true` 后，立即调 `execSettlementNotifyJob(teamId)`。

**文件：** [TradeSettlementOrderService.java]

通知循环：
```java
for (NotifyTaskEntity notifyTask : notifyTaskEntityList) {
    String response = port.groupBuyNotify(notifyTask);  // 发通知
    // 根据结果更新 notify_task 状态
}
```

### 通知出口（路由分发器）

**文件：** [TradePort.java]

通知有两种渠道：MQ（推荐）和 HTTP（兼容）。TradePort 像一个快递站的分拣员——**看一眼地址，决定走哪条路线。**

```java
// 判断规则很简单：
if (notifyUrl.startsWith("MQ:")) {
    // 走 RabbitMQ  → 异步、可靠、可重试
    eventPublisher.publish(routingKey, jsonContent);
} else {
    // 走 HTTP POST → 同步调用对方接口
    groupBuyNotifyService.groupBuyNotify(notifyUrl, jsonContent);
}
```

**通知内容（parameterJson）——就是告诉业务方"这个团有哪些人付了钱"：**
```json
{
    "teamId": "12345678",
    "outTradeNoList": ["单号1", "单号2", ...]
}
```

**为什么要加 Redis 分布式锁？** 假设团购服务部署了3台机器，成团那一刻3台机器都可能触发通知。加锁按 `teamId` 锁住，保证同一个团不会被通知3次。
```

### HTTP 通知

**文件：** [GroupBuyNotifyService.java]

用 OkHttp 发 POST 请求到指定的 URL，返回对方服务的响应。

### MQ 通知（RabbitMQ）

**文件：** [EventPublisher.java]

```java
rabbitTemplate.convertAndSend(exchangeName, routingKey, message, m -> {
    m.getMessageProperties().setDeliveryMode(MessageDeliveryMode.PERSISTENT);  // 消息持久化
    return m;
});
```

- Exchange: `group_buy_market_exchange`（配置在 application-dev.yml）
- RoutingKey: `topic.team_success`（默认值，或由 notifyUrl 指定）
- 消息以 JSON 文本形式发送

### 通知重试补偿（"别让一个团的通知丢了"）

**文件：** [GroupBuyNotifyJob.java]

真实世界里，HTTP 通知可能因为网络问题失败（对方服务挂了、超时了）。怎么办？**记一笔"待办任务"，失败了回头再试。**

```java
@Scheduled(cron = "0 0 8 * * ?")  // 每天早上8点执行一次
public void exec() {
    tradeSettlementOrderService.execSettlementNotifyJob();
    // 扫描 notify_task 表中 status IN (0, 2) 的记录，重新发
}
```

**通知状态机（用人话）：**

```
0 → 待通知    "还没发呢，等着"
1 → 通知成功  "发出去了，对方收到了"
3 → 通知失败  "发了但失败了（次数<5），下次再试"
2 → 重试状态  "失败了5次以上，标记为重试，依然能被捞起来再发"

查询待重试记录的条件：notify_status IN (0, 2)
意思是：新的待通知记录(0) + 超过5次失败的重试记录(2)，都要再发
```

**设计意图：** 网络偶发故障不应该导致通知丢失。定时任务就是兜底保证——**即时通知失败了，第二天早上8点还能捞起来再发。**

---

## 步骤5：RabbitMQ 跨微服务消息传递

**用人话解释：团购服务和商城服务怎么通信？**

两个选择：
- **A方案（HTTP）**：团购服务直接调商城接口"嘿，这个团成了！" → 如果商城挂了，消息丢了
- **B方案（MQ）**：团购服务把消息扔到 RabbitMQ 邮箱里，商城什么时候在线什么时候取 → 消息不丢

本项目**两种都支持**，但实际走的是 MQ 方案。MQ 就像快递驿站——你（团购服务）把包裹放到驿站，收件人（商城服务）自己来取。

```
                       RabbitMQ
团购服务                     │                  支付商城
(8091)                       │                  (8080)
   │                         │                      │
   │  publish                │                      │
   ├────────────────────────►│                      │
   │  exchange:              │                      │
   │  group_buy_market_      │                      │
   │  exchange               │                      │
   │  routing_key:           │                      │
   │  topic.team_success     │                      │
   │                         ├──────────────────────►│
   │                         │  queue:               │  @RabbitListener
   │                         │  s_pay_mall_queue_    │  consumer
   │                         │  2_topic_team_success │
```

**配置对照：**

团购服务配置（[application-dev.yml][application-dev.yml-1]）：
```yaml
rabbitmq:
  config:
    producer:
      exchange: group_buy_market_exchange
      topic_team_success:
        routing_key: topic.team_success
        queue: group_buy_market_queue_2_topic_team_success
```

支付商城配置（[application-dev.yml][application-dev.yml-2]）：
```yaml
rabbitmq:
  config:
    consumer:
      topic_team_success:
        exchange: group_buy_market_exchange      ← 同一个交换机
        routing_key: topic.team_success           ← 同一个routingKey
        queue: s_pay_mall_queue_2_topic_team_success  ← 不同队列（自己消费自己的）
```

**和锁单时 notifyUrl 的关联：**

锁单时，商城侧 [ProductPort.java] 调了 `requestDTO.setNotifyMQ()`，这会把锁单请求里的 notifyConfigVO 设为：
```json
{ "notifyType": "MQ", "notifyMQ": "topic.team_success" }
```

锁单存到数据库时，`notifyUrl` 字段存的是 `MQ:topic.team_success`。成团时 TradePort 识别到 `MQ:` 前缀，走 RabbitMQ 发送。

---

## 步骤6：商城收到成团消息 → 完成最终结算

### 消费者

**文件：** [TeamSuccessTopicListener.java]

```java
@RabbitListener(
    bindings = @QueueBinding(
        value = @Queue(value = "${spring.rabbitmq.config.consumer.topic_team_success.queue}"),
        exchange = @Exchange(value = "${spring.rabbitmq.config.consumer.topic_team_success.exchange}", type = ExchangeTypes.TOPIC),
        key = "${spring.rabbitmq.config.consumer.topic_team_success.routing_key}"
    )
)
public void listener(String message) {
    NotifyRequestDTO requestDTO = JSON.parseObject(message, NotifyRequestDTO.class);
    // 调用商城侧结算
    orderService.changeOrderMarketSettlement(requestDTO.getOutTradeNoList());
}
```

### 商城侧最终结算

**文件：** [OrderService.java]

```java
public void changeOrderMarketSettlement(List<String> outTradeNoList) {
    repository.changeOrderMarketSettlement(outTradeNoList);
}
```

**文件：** [OrderRepository.java]

```java
public void changeOrderMarketSettlement(List<String> outTradeNoList) {
    // 1. 更新订单状态为结算完成
    orderDao.changeOrderMarketSettlement(outTradeNoList);

    // 2. 对每个订单，发支付成功消息（触发发货流程）
    outTradeNoList.forEach(outTradeNo -> {
        PaySuccessMessage paySuccessMessage = PaySuccessMessageEvent.PaySuccessMessage.builder()
            .tradeNo(outTradeNo).build();
        eventPublisher.publish("topic.order_pay_success", JSON.toJSONString(paySuccessMessage));
    });
}
```

### 发货消费者

**文件：** [OrderPaySuccessListener.java]

```java
@RabbitListener(...)
public void listener(String paySuccessMessageJson) {
    PaySuccessMessage paySuccessMessage = JSON.parseObject(paySuccessMessageJson, ...);
    // 模拟发货
    goodsService.changeOrderDealDone(paySuccessMessage.getTradeNo());
}
```

---

## 三、辅助能力模块

除了主链路，还有几个"辅助设施"支撑整个系统：

### DCC——动态配置中心（不重启就能改规则）

**文件：** [DCCService.java] / [DCCController.java]

**解决的问题：** 正常改配置文件要重启服务，线上重启就是事故。DCC 让你**不重启就能改**某些开关。

三个可动态改的开关（注解 `@DCCValue`）：
- `downgradeSwitch:0` — **降级开关**：出问题时把 Redis 查询关了，系统降级跑（虽然功能少了，但不会崩）
- `cutRange:100` — **灰度切量**：按用户hash后两位分流，比如只让30%的用户看到新活动
- `scBlacklist:s02c02` — **渠道黑名单**：某个渠道出问题了，实时封禁

**怎么做到不重启？** DCCController 提供接口把新配置写到 Redis Topic，然后应该有一个监听器消费 Topic 并更新 DCCService 字段。**（当前项目中监听器还没实现，但架构已预留好）**

### Tag——人群标签系统（哪些人能参加活动）

**文件：** [ITagService.java] / [TagService.java] / [TagRepository.java]

**解决的问题：** "新用户专享"、"VIP折扣"、"老客户回馈"——这些都需要圈选特定人群。

流程：
1. 运营在后台导入 Excel 名单（或选数据库查询条件）
2. TagService 把人群数据写入 Redis BitSet
3. 记录执行日志到 `crowd_tags_job` 表
4. 前面说的 TagNode 去 Redis BitSet 查"这个用户在不在名单里"

### 全局统一模型（让所有接口"说同一种话"）

**统一响应：** [Response.java] — 所有接口返回格式都是 `{ code, info, data }`，前端只要判断 code 是不是 "0000" 就知道成功了没

**统一异常：** [AppException.java] — 业务异常统一用这个类抛，带错误码的

**完整错误码：** [ResponseCode.java]（详见第十节完整版）

### 类型框架（两个核心设计模式的骨架）

**文件路径：** `group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/`

1. **策略树（tree/）**：用于首页试算 — 节点自己决定下一个节点是谁
2. **责任链（link/model2/）**：用于锁单/结算校验 — 固定顺序，依次安检

**基础事件类：** [BaseEvent.java] — 所有 MQ 消息的模板，统一包装 `消息ID + 时间戳 + 消息体`

---

## 四、两张核心数据库表的设计思想

### group_buy_order（拼团主表）——管"这个团怎么样了"

| 字段 | 含义 |
|------|------|
| team_id | 团队号（8位随机数） |
| activity_id | 关联哪个活动 |
| target_count | 需要几个人成团 |
| lock_count | 已经锁了几个人（占坑） |
| complete_count | 已经付了几个人 |
| status | 0进行中 / 1已完成 |
| valid_end_time | 团的有效截止时间 |
| notify_url | 成团后通知谁（URL 或 MQ:xxx） |

### group_buy_order_list（拼团子表）——管"每个用户的订单"

| 字段 | 含义 |
|------|------|
| order_id | 订单号（12位随机数） |
| team_id | 属于哪个团 |
| user_id | 谁的订单 |
| out_trade_no | 外部交易单号（幂等键） |
| biz_id | activityId_userId_次数（唯一约束） |
| status | 0创建 / 1已支付 |
| pay_price | 实际支付金额 |

**为什么分两张表？**
- 主表需要频繁更新 `lock_count`、`complete_count`，用 SQL 条件更新做并发控制
- 子表存每个用户的独立数据，用唯一约束防重复参团
- 分开后，单表行锁范围小，并发能力更强

---

## 五、DCCController 在整个链路中的位置

如果你正在看 [DCCController.java]，它属于"辅助能力"线，不在主交易链路上。它的作用是：

```
运维人员 → POST /api/v1/gbm/dcc/update_config (key=scBlacklist, value=s02c02)
         → DCCController 把消息发到 Redis Topic
         → 监听器（代码中暂未看到）消费Topic
         → 更新 DCCService 中 @DCCValue 标注的字段
         → 结算时 SCRuleFilter 调用 dccService.isSCBlackIntercept()
         → 黑名单生效
```

---

## 六、一条完整链路总结（从用户视角）

```
1. 用户打开商品页面
   → MarketIndexController.queryGroupBuyMarketConfig()
   → 策略树: Root → Switch → Market(并行查活动+商品+算折扣) → Tag(查人群) → End(装箱)
   → 返回：原价100，团购价80，已有2人参与，还需3人成团

2. 用户点"¥80 参团"
   → 商城: AliPayController.createPayOrder() → AbstractOrderService.createOrder()
   → 商城先创建本地订单 → ProductPort.lockMarketPayOrder()
   → HTTP POST → 团购: MarketTradeController.lockMarketPayOrder()
   → 幂等检查 → 队伍满检查 → 重新试算 → 责任链校验（活动有效性+限购）
   → TradeRepository.lockMarketPayOrder() 事务写库
   → 返回 orderId + 优惠价 给商城
   → 商城生成支付宝预支付页面 → 用户跳转支付

3. 用户支付成功
   → 支付宝异步回调 → AliPayController.payNotify() → 验签
   → OrderService.changeOrderPaySuccess()
   → 商城更新订单状态 → ProductPort.settlementMarketPayOrder()
   → HTTP POST → 团购: MarketTradeController.settlementMarketPayOrder()
   → 结算责任链: 黑名单→订单存在→支付时间有效→收口
   → TradeRepository.settlementMarketPayOrder() 事务更新
   → 更新子单状态 → 增加完成人数 → 判断是否成团

4. 最后一人支付 → 成团！
   → INSERT notify_task → 立即通知
   → TradePort.groupBuyNotify()
   → 识别到 notifyUrl = "MQ:topic.team_success"
   → EventPublisher.publish("topic.team_success", json)
   → RabbitMQ Exchange: group_buy_market_exchange

5. 消息跨越微服务
   → RabbitMQ 投递到 queue: s_pay_mall_queue_2_topic_team_success

6. 商城收到成团消息
   → TeamSuccessTopicListener.listener(message)
   → orderService.changeOrderMarketSettlement(outTradeNoList)
   → 更新订单为"已结算"
   → 发 OrderPaySuccess 消息 → OrderPaySuccessListener 消费 → 执行发货
```

---

## 七、面试高频追问速答

**Q: 为什么锁单前要重新试算？**
A: 前端传的价格不可信。活动状态、价格、人群规则可能在用户浏览和点击之间发生了变化，后端必须用最新数据重算。

**Q: 怎么防止超卖？**
A: SQL 条件更新 `WHERE lock_count < target_count`，结合行锁，保证不会超过目标人数。

**Q: 策略树和责任链有什么区别？**
A: 策略树是**节点决定下一节点**（灵活路由），责任链是**固定顺序依次执行**。试算需要灵活路由（数据缺失走ErrorNode，正常走TagNode），校验需要固定顺序。

**Q: 为什么通知还要加 Redis 锁？**
A: 防止多实例部署时，同一个团的通知被多个实例同时发送。分布式锁按 teamId 加锁。

**Q: 通知失败了怎么办？**
A: 定时任务 `GroupBuyNotifyJob` 扫描 `notify_task` 表中未成功的记录，重试最多5次。超过5次标记为"重试"状态，依然可被再次捞出。

**Q: 为什么要分两个微服务？**
A: 商城负责通用的商品浏览、用户登录、支付能力；团购引擎负责拼团逻辑。二者职责不同，可独立部署、独立扩缩容。商城可以对接多个营销引擎（拼团、秒杀、满减），营销引擎也可以服务多个商城。

---

## 八、支付商城的完整子系统（文档中未详述的部分）

文档前七章聚焦"拼团全链路"，支付商城侧只展示了和拼团直接交互的部分。下面补全支付商城剩余的完整子系统。

### 8.1 微信扫码登录子系统

**完整的微信登录链路：**

```
用户浏览器                          支付商城                          微信公众号服务器
    │                                  │                                  │
    │ GET /api/v1/login/               │                                  │
    │   weixin_qrcode_ticket           │                                  │
    ├──────────────────────────────────►│                                  │
    │                                  │ LoginPort.createQrCodeTicket()   │
    │                                  ├──────────────────────────────────►│
    │                                  │   ①先获取 access_token            │
    │                                  │   (Guava Cache缓存，避免频繁请求)   │
    │                                  │                                  │
    │                                  │   ②用token+scene_id生成ticket     │
    │                                  │◄──────────────────────────────────┤
    │  返回ticket（前端用ticket         │                                  │
    │  生成微信扫码二维码）              │                                  │
    │◄──────────────────────────────────┤                                  │
    │                                  │                                  │
    │ 用户扫码关注公众号                 │                                  │
    │                                  │ 微信服务器回调                    │
    │                                  │ POST /api/v1/weixin/portal/     │
    │                                  │   receive（事件推送）              │
    │                                  │◄──────────────────────────────────┤
    │                                  │ WeixinPortalController.post()    │
    │                                  │ → 解析XML得到事件类型              │
    │                                  │ → 如果是SCAN事件(扫码)             │
    │                                  │ → loginService.saveLoginState()   │
    │                                  │   把 openid → ticket 映射         │
    │                                  │   存入 Guava Cache (openidToken)  │
    │                                  │ → loginPort.sendLoginTemplate()   │
    │                                  │   向用户发"登录成功"模板消息        │
    │                                  │                                  │
    │ 前端轮询 GET /api/v1/login/       │                                  │
    │   check_login?ticket=xxx         │                                  │
    ├──────────────────────────────────►│                                  │
    │                                  │ loginService.checkLogin(ticket)  │
    │                                  │ → openidToken.getIfPresent(ticket)│
    │  返回 openidToken（登录成功）      │                                  │
    │◄──────────────────────────────────┤                                  │
```

**涉及文件：**
- [LoginController.java]：`/api/v1/login/weixin_qrcode_ticket`（生成ticket）、`/api/v1/login/check_login`（轮询登录结果）
- [WeixinPortalController.java]：`/api/v1/weixin/portal/receive`（微信服务器回调，含GET验签 + POST事件处理）
- [WeixinLoginService.java]：核心登录逻辑——生成二维码ticket、检查登录状态、扫码后保存状态并发送模板消息
- [LoginPort.java]：通过 Retrofit 调微信 API——获取 access_token（有 Guava Cache 缓存）、创建二维码、发模板消息
- [IWeixinApiService.java]：Retrofit 接口定义——`getToken()`、`createQrCode()`、`sendMessage()`
- [GuavaConfig.java]：配置两个 Guava Cache——`weixinAccessToken`（access_token缓存）、`openidToken`（登录状态缓存）

**关键设计点：**
1. **access_token 用 Guava Cache 缓存**：避免每次生成二维码都调微信API（有频率限制）
2. **登录状态也用 Guava Cache**：`ticket → openid` 映射存在内存中，前端轮询查询
3. **微信服务器回调分 GET/POST**：GET 做签名验证（首次配置），POST 接收真实事件
4. **扫码成功发模板消息**：用户扫完码后，公众号向用户发送"登录成功"消息

### 8.2 订单维护定时任务（"保洁阿姨"）

支付商城有两个独立的定时任务在后台默默打扫：

**任务1：超时关单 — 每10分钟清理"占着茅坑不拉屎"的订单**
- 文件：[TimeoutCloseOrderJob.java]
- 逻辑：找出"创建超过30分钟还没付钱"的订单 → 关了
- 为什么？：用户可能生成订单后反悔了，一直不付钱会锁住库存

**任务2：支付回调补偿 — 每30分钟确认"钱到了没"**
- 文件：[NoPayNotifyOrderJob.java]
- 逻辑：找出"超过1分钟没收到支付宝回调"的订单 → 主动打电话问支付宝"这笔钱付了没？"
- 为什么？：支付宝异步通知可能因为网络抖动丢了，定时补偿兜底

**和我们前面讲的团购侧的 GroupBuyNotifyJob 不是一个东西！** 团购侧的是"成团通知没发出去，重发"，商城侧的是"支付确认没收到，重查"。

### 8.3 订单状态生命周期

支付商城的订单状态变迁（`pay_order.status` 字段）：

```
CREATE ──► PAY_WAIT ──► PAY_SUCCESS ──► MARKET ──► DEAL_DONE
  │                       │               │
  │                       │               └── 拼团订单收到成团通知后
  │                       │                   变为 MARKET（已结算）
  │                       │
  │                       └── 非拼团订单直接跳到 DEAL_DONE
  │
  └── PAY_WAIT 超过30分钟 → CLOSE（超时关单）
```

**状态说明：**
| 状态 | 含义 | 触发条件 |
|------|------|---------|
| CREATE | 订单已创建 | 用户点击下单，创建本地订单 |
| PAY_WAIT | 等待支付 | 创建支付宝预支付单后 |
| PAY_SUCCESS | 支付成功 | 支付宝回调或定时补偿确认 |
| MARKET | 拼团已结算 | 收到成团通知后 |
| DEAL_DONE | 交易完成/已发货 | 发货消费者处理完后 |
| CLOSE | 已关闭 | 超时未支付自动关单 |

对应枚举类：[OrderStatusVO.java]

### 8.4 商品查询（当前是 Mock）

**文件：** [ProductRPC.java]

当前代码中商品查询是一个硬编码的假实现——不管查什么商品都返回"测试商品，¥1.68"。真实项目中这会被替换为真正的 RPC（调商品中心服务）。

### 8.5 发货子系统（事件驱动解耦）

成团结算完成后，商城对每个订单发一条 `topic.order_pay_success` 消息，发货监听器收到后把订单改为 `DEAL_DONE`（已发货）。

**为什么"自己发消息自己消费"？** 这是事件驱动架构——下单模块不需要知道"发货"的任何细节，它只要喊一声"钱收到了！"，谁来听、怎么处理都不关它的事。以后加积分、返利、优惠券，加新消费者就行。

### 8.6 测试接口（验证通知链路）

**文件：** [TestApiClientController.java]

`POST /api/v1/test/group_buy_notify` — 一个简单的打桩接口，用来模拟第三方收到拼团回调。开发阶段方便单独验证"通知发出来了没有"。

### 8.7 两个 EventPublisher（各管各的交换机）

两个微服务各有一个 `EventPublisher`，名字一样但发往不同的 RabbitMQ Exchange，互不干扰：

| 谁的 | Exchange | 发的消息 |
|------|----------|---------|
| 团购服务 | `group_buy_market_exchange` | "团成了！" (`topic.team_success`) |
| 支付商城 | `s_pay_mall_exchange` | "钱到了！" (`topic.order_pay_success`) |

---

## 九、完整的数据库表结构（10张表一览）

工程涉及两个数据库、共10张表。之前只详述了 `group_buy_order` 和 `group_buy_order_list`，下面把全部表列出来。

### 9.1 团购市场数据库（group_buy_market）— 9张表

**核心业务四张表：**

| 表名 | 一句话 | 关键字段 |
|------|--------|---------|
| `group_buy_activity` | 活动配置 | activity_id, source, channel, goods_id, discount_id, target, valid_time, status, tag_id, tag_scope |
| `group_buy_discount` | 折扣规则 | discount_id, market_plan(ZJ/MJ/ZK/NC), market_expr, discount_type, tag_id |
| `sc_sku_activity` | **三方映射** | source + channel + goodsId → activityId |
| `sku` | 商品信息 | goods_id, goods_name, original_price |

**sc_sku_activity 是最容易被忽略但最关键的表。** 它就像一个路由表——"从微信小程序来的、在秒杀频道看到的商品A，应该走活动编号100123"。

**交易表：**

| 表名 | 一句话 |
|------|--------|
| `group_buy_order` | 拼团主表（管团队进度） |
| `group_buy_order_list` | 拼团子表（管个人订单） |

**辅助表：**

| 表名 | 一句话 |
|------|--------|
| `notify_task` | 通知任务（待发、已发、失败重试） |
| `crowd_tags` | 人群标签定义 |
| `crowd_tags_detail` | 人群标签用户明细 |
| `crowd_tags_job` | 标签写入Redis的执行日志 |

### 9.2 支付商城数据库（s-pay-mall）— 1张表

| 表名 | 关键字段 |
|------|---------|
| `pay_order` | order_id, user_id, product_id, total_amount, pay_amount, market_type, market_deduction_amount, status, pay_url, pay_time |

status 流转：CREATE → PAY_WAIT → PAY_SUCCESS → MARKET → DEAL_DONE（或 PAY_WAIT → CLOSE）

---

## 十、完整错误码速查

团购侧（[ResponseCode.java]）全部错误码及含义：

```
通用码：
  0000 — 成功
  0001 — 未知失败
  0002 — 非法参数
  0003 — 唯一索引冲突（bizId重复，防重复参团用的）
  0004 — 更新记录为0（并发冲突，比如最后一个人同时点了两次）
  0005 — HTTP调用异常

业务码 E 系列：
  E0001 — 找不到这种折扣计算方式（marketPlan配错了？）
  E0002 — 没有拼团配置（活动或商品不存在）
  E0003 — 降级拦截（开关关了，暂时不提供拼团）
  E0004 — 灰度切量拦截（这用户不在灰度范围内）
  E0005 — 拼团队伍满了
  E0006 — 这团已经结束了（锁单时队伍目标已达成）
  E0007 — 你不在活动人群里

校验码 E01 系列：
  E0101 — 活动没生效
  E0102 — 不在活动时间内
  E0103 — 你买太多次了，超过限购
  E0104 — 订单不存在或已退单
  E0105 — 这个渠道被封了（黑名单）
  E0106 — 付钱时团已经过期了
```

支付商城侧只有三个通用码：SUCCESS、UN_ERROR、ILLEGAL_PARAMETER。

---

## 十一、两个 EventPublisher

两个微服务各有一个 `EventPublisher`，名字相同，但发往不同的 RabbitMQ Exchange。**这是设计好的隔离**——团购消息和商城消息井水不犯河水。

---

## 十二、DCC 动态配置的现状

DCC 的目标是"不重启就能改线上配置"。当前：
- ✅ DCCController 能接收配置变更 → 发到 Redis Topic
- ✅ DCCService 有默认值兜底（如黑名单默认封禁 s02c02）
- ❌ Redis Topic 监听器还没实现 → 配置变更消息发出来了但没人收

所以目前**只能手动改代码里的默认值然后重启生效**。不过架构已预留好坑位，补上监听器即可。

---

## 十三、GroupBuyNotifyJob 调度时间

当前是**每天早上8点执行一次**（`cron = "0 0 8 * * ?"`）。旧版注释掉的每15秒是开发调试用的，生产环境不会那么高频。

[MarketIndexController.java]: ../group-buy-market-trigger/src/main/java/cn/bugstack/trigger/http/MarketIndexController.java
[GoodsMarketRequestDTO]: ../group-buy-market-api/src/main/java/cn/bugstack/api/dto/GoodsMarketRequestDTO.java
[GoodsMarketResponseDTO]: ../group-buy-market-api/src/main/java/cn/bugstack/api/dto/GoodsMarketResponseDTO.java
[IndexGroupBuyMarketServiceImpl.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/IndexGroupBuyMarketServiceImpl.java
[StrategyHandler.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/tree/StrategyHandler.java
[AbstractMultiThreadStrategyRouter.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/tree/AbstractMultiThreadStrategyRouter.java
[StrategyMapper.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/tree/StrategyMapper.java
[DefaultActivityStrategyFactory.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/factory/DefaultActivityStrategyFactory.java
[AbstractGroupBuyMarketSupport.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/AbstractGroupBuyMarketSupport.java
[RootNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/RootNode.java
[SwitchNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/SwitchNode.java
[MarketNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/MarketNode.java
[QueryGroupBuyActivityDiscountVOThreadTask]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/thread/QueryGroupBuyActivityDiscountVOThreadTask.java
[QuerySkuVOFromDBThreadTask]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/thread/QuerySkuVOFromDBThreadTask.java
[IDiscountCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/IDiscountCalculateService.java
[AbstractDiscountCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/AbstractDiscountCalculateService.java
[ZJCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/impl/ZJCalculateService.java
[MJCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/impl/MJCalculateService.java
[ZKCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/impl/ZKCalculateService.java
[NCalculateService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/discount/impl/NCalculateService.java
[TagNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/TagNode.java
[RedissonService.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/redis/RedissonService.java
[IRedisService.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/redis/IRedisService.java
[EndNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/EndNode.java
[TrialBalanceEntity]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/model/entity/TrialBalanceEntity.java
[ErrorNode.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/service/trial/node/ErrorNode.java
[ActivityRepository.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/repository/ActivityRepository.java
[IActivityRepository]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/activity/adapter/repository/IActivityRepository.java
[group_buy_order_mapper.xml]: ../group-buy-market-app/src/main/resources/mybatis/mapper/group_buy_order_mapper.xml
[group_buy_order_list_mapper.xml]: ../group-buy-market-app/src/main/resources/mybatis/mapper/group_buy_order_list_mapper.xml
[AliPayController.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/http/AliPayController.java
[MarketTradeController.java]: ../group-buy-market-trigger/src/main/java/cn/bugstack/trigger/http/MarketTradeController.java
[LockMarketPayOrderRequestDTO]: ../group-buy-market-api/src/main/java/cn/bugstack/api/dto/LockMarketPayOrderRequestDTO.java
[AbstractOrderService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/order/service/AbstractOrderService.java
[ProductPort]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/port/ProductPort.java
[ProductPort.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/port/ProductPort.java
[IGroupBuyMarketService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/gateway/IGroupBuyMarketService.java
[TradeLockOrderService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/TradeLockOrderService.java
[GroupBuyOrderAggregate.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/model/aggregate/GroupBuyOrderAggregate.java
[ILogicHandler.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/link/model2/handler/ILogicHandler.java
[BusinessLinkedList.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/link/model2/chain/BusinessLinkedList.java
[LinkArmory.java]: group-buy-market-types/src/main/java/cn/bugstack/types/design/framework/link/model2/LinkArmory.java
[TradeLockRuleFilterFactory.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/factory/TradeLockRuleFilterFactory.java
[ActivityUsabilityRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/filter/ActivityUsabilityRuleFilter.java
[UserTakeLimitRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/lock/filter/UserTakeLimitRuleFilter.java
[TradeRepository.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/repository/TradeRepository.java
[OrderService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/order/service/OrderService.java
[SettlementMarketPayOrderRequestDTO]: ../group-buy-market-api/src/main/java/cn/bugstack/api/dto/SettlementMarketPayOrderRequestDTO.java
[TradeSettlementOrderService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/TradeSettlementOrderService.java
[GroupBuyTeamSettlementAggregate.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/model/aggregate/GroupBuyTeamSettlementAggregate.java
[TradeSettlementRuleFilterFactory.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/factory/TradeSettlementRuleFilterFactory.java
[SCRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/filter/SCRuleFilter.java
[OutTradeNoRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/filter/OutTradeNoRuleFilter.java
[SettableRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/filter/SettableRuleFilter.java
[EndRuleFilter.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/trade/service/settlement/filter/EndRuleFilter.java
[TradePort.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/port/TradePort.java
[GroupBuyNotifyService.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/gateway/GroupBuyNotifyService.java
[EventPublisher.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/event/EventPublisher.java
[GroupBuyNotifyJob.java]: ../group-buy-market-trigger/src/main/java/cn/bugstack/trigger/job/GroupBuyNotifyJob.java
[application-dev.yml-1]: ../group-buy-market-app/src/main/resources/application-dev.yml
[application-dev.yml-2]: ../s-pay-mall-ddd/s-pay-mall-ddd-app/src/main/resources/application-dev.yml
[TeamSuccessTopicListener.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/listener/TeamSuccessTopicListener.java
[OrderRepository.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/repository/OrderRepository.java
[OrderPaySuccessListener.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/listener/OrderPaySuccessListener.java
[DCCService.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/dcc/DCCService.java
[DCCController.java]: ../group-buy-market-trigger/src/main/java/cn/bugstack/trigger/http/DCCController.java
[ITagService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/Tag/service/ITagService.java
[TagService.java]: ../group-buy-market-domain/src/main/java/cn/bugstack/domain/Tag/service/TagService.java
[TagRepository.java]: ../group-buy-market-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/repository/TagRepository.java
[Response.java]: ../group-buy-market-api/src/main/java/cn/bugstack/api/response/Response.java
[AppException.java]: ../group-buy-market-types/src/main/java/cn/bugstack/types/exception/AppException.java
[ResponseCode.java]: ../group-buy-market-types/src/main/java/cn/bugstack/types/enums/ResponseCode.java
[BaseEvent.java]: ../group-buy-market-types/src/main/java/cn/bugstack/types/event/BaseEvent.java
[LoginController.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/http/LoginController.java
[WeixinPortalController.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/http/WeixinPortalController.java
[WeixinLoginService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/auth/service/WeixinLoginService.java
[LoginPort.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/port/LoginPort.java
[IWeixinApiService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/gateway/IWeixinApiService.java
[GuavaConfig.java]: ../group-buy-market-app/src/main/java/cn/bugstack/config/GuavaConfig.java
[TimeoutCloseOrderJob.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/job/TimeoutCloseOrderJob.java
[NoPayNotifyOrderJob.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-trigger/src/main/java/cn/bugstack/trigger/job/NoPayNotifyOrderJob.java
[OrderStatusVO.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/order/model/valobj/OrderStatusVO.java
[ProductRPC.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/gateway/ProductRPC.java
[GoodsService.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-domain/src/main/java/cn/bugstack/domain/goods/service/GoodsService.java
[GoodsRepository.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/adapter/repository/GoodsRepository.java
[TestApiClientController.java]: ../group-buy-market-trigger/src/main/java/cn/bugstack/trigger/http/TestApiClientController.java
[EventPublisher.java（s-pay-mall-ddd版）]: ../s-pay-mall-ddd/s-pay-mall-ddd-infrastructure/src/main/java/cn/bugstack/infrastructure/event/EventPublisher.java
[application-dev.yml（s-pay-mall-ddd）]: ../s-pay-mall-ddd/s-pay-mall-ddd-app/src/main/resources/application-dev.yml
[ResponseCode.java（s-pay-mall-ddd）]: ../s-pay-mall-ddd/s-pay-mall-ddd-types/src/main/java/cn/bugstack/types/enums/ResponseCode.java
[Retrofit2Config.java]: ../s-pay-mall-ddd/s-pay-mall-ddd-app/src/main/java/cn/bugstack/config/Retrofit2Config.java
[GuavaConfig.java（s-pay-mall-ddd版）]: ../s-pay-mall-ddd/s-pay-mall-ddd-app/src/main/java/cn/bugstack/config/GuavaConfig.java
