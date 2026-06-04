/**
 * 小傅哥 - 拼团项目 - 首页核心逻辑
 * 集成功能：轮播图、倒计时、配置加载、锁单交易、支付结算
 */

// ==========================================
// 工具函数与类 (移至全局作用域，修复 index.html 无法调用的问题)
// ==========================================

/**
 * 工具：获取 Cookie
 */
function getCookie(name) {
    let cookieArr = document.cookie.split(";");
    for (let i = 0; i < cookieArr.length; i++) {
        let cookiePair = cookieArr[i].split("=");
        if (name == cookiePair[0].trim()) {
            return decodeURIComponent(cookiePair[1]);
        }
    }
    return null;
}

/**
 * 工具：生成随机数字字符串
 */
function generateRandomNumber(length) {
    let result = '';
    for (let i = 0; i < length; i++) {
        result += Math.floor(Math.random() * 10);
    }
    return result;
}

/**
 * 工具：倒计时类
 */
class Countdown {
    constructor(element, initialTime) {
        this.element = element;
        this.remaining = this.parseTime(initialTime);
        this.timer = null;
        this.start();
    }

    parseTime(timeString) {
        if (!timeString) return 0;
        const parts = timeString.split(':').map(Number);
        if (parts.length === 3) {
            return parts[0] * 3600 + parts[1] * 60 + parts[2];
        }
        return 0;
    }

    formatTime(seconds) {
        const h = Math.floor(seconds / 3600).toString().padStart(2, '0');
        const m = Math.floor((seconds % 3600) / 60).toString().padStart(2, '0');
        const s = (seconds % 60).toString().padStart(2, '0');
        return `${h}:${m}:${s}`;
    }

    update() {
        this.remaining--;
        if (this.remaining <= 0) {
            this.element.textContent = '00:00:00';
            this.stop();
            return;
        }
        this.element.textContent = this.formatTime(this.remaining);
    }

    start() {
        // 防止重复启动
        if (this.timer) clearInterval(this.timer);
        this.timer = setInterval(() => this.update(), 1000);
    }

    stop() {
        clearInterval(this.timer);
    }
}

// ==========================================
// 页面加载后的核心逻辑
// ==========================================

document.addEventListener('DOMContentLoaded', function () {
    // ==========================================
    // 1. 基础配置与状态
    // ==========================================
    const baseUrl = "http://127.0.0.1:8080";
    let outTradeNo = ""; // 当前交易单号状态

    // 获取用户信息 (现在可以正常调用全局的 getCookie 了)
    const userId = getCookie("username");
    if (!userId) {
        // 未登录则跳转（实际开发中请确保目录下有 login.html）
        console.log("用户未登录，跳转登录页");
        window.location.href = "login.html";
        return;
    }

    // ==========================================
    // 2. 初始化页面组件
    // ==========================================
    initCarousel(); // 初始化轮播图
    loadGroupBuyData(); // 加载商品和拼团数据
    bindModalEvents(); // 绑定支付弹窗的基础事件

    // ==========================================
    // 3. 核心业务逻辑函数
    // ==========================================

    /**
     * 加载拼团市场配置数据
     */
    function loadGroupBuyData() {
        fetch(baseUrl + '/api/v1/gbm/index/query_group_buy_market_config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                userId: userId,
                source: "s01",
                channel: "c01",
                goodsId: "9890001"
            })
        })
            .then(response => response.json())
            .then(res => {
                if (res.code !== '0000') {
                    console.error("加载配置失败:", res.info);
                    return;
                }
                renderPage(res.data);
            })
            .catch(err => console.error("网络请求异常:", err));
    }

    /**
     * 渲染页面数据
     */
    function renderPage(data) {
        const { goods, teamList, teamStatistic } = data;

        // 1. 更新优惠信息文本
        const promotionText = document.querySelector('.promotion-text');
        if (promotionText) {
            promotionText.textContent = `直降 ¥${goods.deductionPrice.toFixed(0)}，${teamStatistic.allTeamUserCount}人再抢，参与马上抢到`;
        }

        // 2. 更新底部按钮信息
        const buyAloneBtn = document.querySelector('.buy-alone');
        const groupBuyBtn = document.querySelector('.group-buy');

        if (buyAloneBtn) {
            buyAloneBtn.textContent = `单独购买(￥${goods.originalPrice.toFixed(0)})`;
            buyAloneBtn.dataset.price = goods.originalPrice;
            // 单独购买只负责展示弹窗，不走锁单逻辑（根据你的HTML逻辑）
            buyAloneBtn.onclick = function () { showPaymentModal(this.dataset.price); };
        }

        if (groupBuyBtn) {
            groupBuyBtn.textContent = `开团购买(￥${goods.payPrice.toFixed(0)})`;
            groupBuyBtn.dataset.price = goods.payPrice;
            // 开团购买触发锁单逻辑
            groupBuyBtn.onclick = handleGroupTransaction;
        }

        // 3. 渲染拼团列表
        const groupListContainer = document.querySelector('.group-list');
        groupListContainer.innerHTML = ''; // 清空旧数据

        if (!teamList || teamList.length === 0) {
            groupListContainer.innerHTML = `
                <div class="group-item empty-tips" style="justify-content:center; padding:20px; color:#666;">
                    <div class="tips-content">小伙伴，赶紧去开团吧，做村里最靓的仔！🎉</div>
                </div>`;
        } else {
            teamList.forEach(team => {
                // 如果当前用户已经在某个团里，记录交易单号
                if (userId == team.userId) {
                    outTradeNo = team.outTradeNo;
                }

                const remaining = team.targetCount - team.lockCount;

                // 构建列表项 HTML
                const itemHtml = `
                    <div class="group-item">
                        <div>
                            <div class="user-info" data-teamId="${team.teamId}">${team.userId}</div>
                            <div class="group-status">
                                <span>组队仅剩${remaining}人，拼单即将结束</span>
                                <span class="countdown">${team.validTimeCountdown}</span>
                            </div>
                        </div>
                        <div class="right">
                            <button class="group-btn" data-price="${goods.payPrice.toFixed(0)}">参与拼团</button>
                        </div>
                    </div>`;

                // 将字符串转为 DOM 元素以便绑定事件
                const tempDiv = document.createElement('div');
                tempDiv.innerHTML = itemHtml;
                const newItem = tempDiv.firstElementChild;

                // 绑定“参与拼团”点击事件
                const joinBtn = newItem.querySelector('.group-btn');
                joinBtn.addEventListener('click', handleGroupTransaction);

                groupListContainer.appendChild(newItem);
            });
        }

        // 4. 启动所有倒计时
        document.querySelectorAll('.countdown').forEach(el => {
            new Countdown(el, el.textContent);
        });
    }

    /**
     * 处理拼团/开团交易（锁单逻辑）
     * 对应接口：/lock_market_pay_order
     */
    function handleGroupTransaction(e) {
        const btn = e.target;
        const price = btn.dataset.price;

        // 如果已经有交易单号（outTradeNo），说明已下单，直接支付
        if (outTradeNo) {
            showPaymentModal(price, outTradeNo);
            return;
        }

        // 获取 teamId
        // 1. 如果是点击列表里的“参与拼团”，从 DOM 获取 teamId
        // 2. 如果是点击底部的“开团购买”，teamId 为 null
        let teamId = null;
        if (btn.classList.contains('group-btn')) {
            const groupItem = btn.closest('.group-item');
            const userInfo = groupItem.querySelector('.user-info');
            teamId = userInfo.dataset.teamid;
        }

        // 生成一个新的临时交易单号用于请求 (现在可以正常调用全局的 generateRandomNumber 了)
        const currentTradeNo = generateRandomNumber(12);

        // 构造请求参数
        const postData = {
            userId: userId,
            teamId: teamId, // 有值=参团，null=开团
            activityId: 100123,
            goodsId: "9890001",
            source: "s01",
            channel: "c01",
            outTradeNo: currentTradeNo,
            notifyUrl: baseUrl + "/api/v1/test/group_buy_notify",
            notifyConfigVO: {
                notifyType: "HTTP",
                notifyUrl: baseUrl + "/api/v1/test/group_buy_notify"
            }
        };

        // 调用锁单接口
        fetch(baseUrl + '/api/v1/gbm/trade/lock_market_pay_order', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(postData)
        })
            .then(response => response.json())
            .then(res => {
                if (res.code === '0000' || res.code === 'E0006') { // E0006代表拼单完结等特殊情况，视业务逻辑可能也展示
                    // 锁单成功，更新全局交易单号
                    outTradeNo = currentTradeNo;
                    showPaymentModal(price, outTradeNo);
                } else {
                    alert(`无法参与: ${res.info} (${res.code})`);
                }
            })
            .catch(error => {
                console.error('锁单请求失败:', error);
                alert("系统繁忙，请稍后再试");
            });
    }

    /**
     * 结算订单（支付完成）
     * 对应接口：/settlement_market_pay_order
     */
    function settleOrder() {
        if (!outTradeNo) {
            alert("异常：无交易单号");
            return;
        }

        const postData = {
            source: "s01",
            channel: "c01",
            userId: userId,
            outTradeNo: outTradeNo,
            outTradeTime: new Date() // JSON stringify 会自动转格式，后端若需特定格式需处理
        };

        fetch(baseUrl + '/api/v1/gbm/trade/settlement_market_pay_order', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(postData)
        })
            .then(response => response.json())
            .then(res => {
                if (res.code === '0000') {
                    alert('支付结算成功！恭喜上车！');
                    hidePaymentModal();
                    window.location.reload(); // 刷新页面更新状态
                } else {
                    alert(`结算失败：${res.info}`);
                }
            })
            .catch(error => {
                console.error('结算请求失败:', error);
                alert('网络连接异常');
            });
    }

    // ==========================================
    // 4. UI 交互与工具函数
    // ==========================================

    const modal = document.getElementById("paymentModal");
    const paymentAmountEl = document.getElementById("paymentAmount");
    const outTradeNoEl = document.getElementById("outTradeNo");

    function showPaymentModal(price, tradeNo) {
        paymentAmountEl.textContent = `支付金额：￥${price}`;
        // 如果传了单号就显示，没传（单独购买）就不显示
        if (outTradeNoEl) {
            outTradeNoEl.textContent = tradeNo ? `交易单号：${tradeNo}` : '';
        }
        modal.style.display = "block";
    }

    function hidePaymentModal() {
        modal.style.display = "none";
    }

    function bindModalEvents() {
        // 取消支付
        document.getElementById("cancelPayment").addEventListener("click", hidePaymentModal);

        // 确认支付（结算）
        document.getElementById("completePayment").addEventListener("click", settleOrder);

        // 点击遮罩关闭
        window.addEventListener("click", (event) => {
            if (event.target == modal) hidePaymentModal();
        });
    }

    // 轮播图逻辑
    function initCarousel() {
        const swiperWrapper = document.querySelector('.swiper-wrapper');
        const pagination = document.querySelector('.swiper-pagination');
        if (!swiperWrapper || !pagination) return;

        let currentIndex = 0;
        // 创建分页点
        for (let i = 0; i < 3; i++) {
            const dot = document.createElement('div');
            dot.className = `swiper-dot${i === 0 ? ' active' : ''}`;
            pagination.appendChild(dot);
        }
        // 自动轮播
        setInterval(() => {
            currentIndex = (currentIndex + 1) % 3;
            swiperWrapper.style.transform = `translateX(-${currentIndex * 100}%)`;
            document.querySelectorAll('.swiper-dot').forEach((dot, index) => {
                dot.className = `swiper-dot${index === currentIndex ? ' active' : ''}`;
            });
        }, 3000);
    }
});