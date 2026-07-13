# group-buy-market-web

Vue 3 + TypeScript 前端工程，独立承接原 `s-pay-mall-ddd/docs/nginx/html` 静态页能力。

旧 HTML/JS/CSS 文件保留在原目录，本工程不依赖旧页面路径。

## 本地开发

后端开发端口：

```text
s-pay-mall-ddd: http://127.0.0.1:8080
group-buy-market: http://127.0.0.1:8091
```

启动前端：

```bash
npm install
npm run dev
```

`npm run dev` 会先检查 `s-pay-agent` 的 `8808` 健康端点；未运行时会依次尝试本机
Anaconda、Miniconda 和 PATH 中的 Python，健康检查通过后才启动 Vite。需要指定环境时，
设置 `S_PAY_AGENT_PYTHON` 环境变量即可。仅启动 Vue 时使用 `npm run dev:ui`。

Vite 代理：

```text
/mall-api   -> http://127.0.0.1:8080
/market-api -> http://127.0.0.1:8091
```

## 页面

```text
/login              微信二维码登录 + 浏览器指纹无感登录
/                   商品拼团首页
/orders             我的订单、分页、退单
/pay-callback-test  支付回查测试
/ops                只读 Agent 运维诊断 iframe（不影响商城业务路由）
```

## 检查

```bash
npm run type-check
npm run build
```

部署 `/ops` 前必须配置 `VITE_AGENT_CONSOLE_URL` 为可从浏览器访问的 Agent 工作台地址。
开发模式才允许回退到本机 `http://127.0.0.1:8808/`；生产构建不会把浏览器本机地址当成
Agent 服务。
