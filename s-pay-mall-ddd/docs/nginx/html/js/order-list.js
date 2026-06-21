class OrderListManager {
    constructor() {
        this.userId = AppUtils.getUserIdFromUrl();
        this.lastId = null;
        this.pageSize = 10;
        this.hasMore = true;
        this.loading = false;
        this.currentRefundOrderId = null;

        if (this.userId) {
            this.init();
        }
    }

    init() {
        this.bindEvents();
        this.displayUserId();
        this.loadOrderList();
    }

    bindEvents() {
        document.getElementById('loadMoreBtn').addEventListener('click', () => {
            this.loadOrderList();
        });

        document.getElementById('cancelRefund').addEventListener('click', () => {
            this.hideRefundModal();
        });

        document.getElementById('confirmRefund').addEventListener('click', () => {
            this.processRefund();
        });

        document.getElementById('refundModal').addEventListener('click', (event) => {
            if (event.target.id === 'refundModal') {
                this.hideRefundModal();
            }
        });
    }

    displayUserId() {
        const userIdElement = document.getElementById('userIdDisplay');
        if (userIdElement) {
            userIdElement.textContent = `用户ID: ${AppUtils.obfuscateUserId(this.userId)}`;
        }
    }

    async loadOrderList() {
        if (this.loading || !this.hasMore) return;

        this.loading = true;
        this.showLoading();

        try {
            const response = await fetch(AppConfig.sPayMallUrl + '/api/v1/alipay/query_user_order_list', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    userId: this.userId,
                    lastId: this.lastId,
                    pageSize: this.pageSize
                })
            });

            const result = await response.json();

            if (result.code === '0000' && result.data) {
                this.renderOrderList(result.data.orderList, this.lastId === null);
                this.hasMore = result.data.hasMore;
                this.lastId = result.data.lastId;
                this.updateLoadMoreButton();
            } else {
                this.showError('加载订单列表失败: ' + (result.info || '未知错误'));
            }
        } catch (error) {
            console.error('加载订单列表出错:', error);
            this.showError('网络错误，请稍后重试');
        } finally {
            this.loading = false;
            this.hideLoading();
        }
    }

    renderOrderList(orders, isFirstLoad = false) {
        const orderListElement = document.getElementById('orderList');
        const emptyStateElement = document.getElementById('emptyState');

        if (isFirstLoad) {
            orderListElement.innerHTML = '';
        }

        if (orders && orders.length > 0) {
            emptyStateElement.style.display = 'none';
            orders.forEach(order => {
                orderListElement.appendChild(this.createOrderElement(order));
            });
        } else if (isFirstLoad) {
            emptyStateElement.style.display = 'block';
        }
    }

    createOrderElement(order) {
        const orderDiv = document.createElement('div');
        const status = order.status || '';
        const refundDisabled = status === 'CLOSE' || status === 'WAIT_REFUND';
        const refundText = status === 'CLOSE' ? '已关闭' : (status === 'WAIT_REFUND' ? '退款中' : '申请退单');

        orderDiv.className = 'order-item';
        orderDiv.innerHTML = `
            <div class="order-header">
                <div class="order-id">订单号: <span class="order-id-text">${order.orderId}</span></div>
                <div class="order-status status-${status.toLowerCase().replace(/_/g, '-')}">${this.getStatusText(status)}</div>
            </div>
            <div class="order-content">
                <div class="product-name">${order.productName || '商品名称'}</div>
                <div class="order-details">
                    <div class="order-time">${this.formatTime(order.orderTime)}</div>
                    <div class="pay-amount">￥${order.payAmount || order.totalAmount || '0.00'}</div>
                </div>
            </div>
            <div class="order-actions">
                <button class="refund-btn"
                        onclick="orderManager.showRefundModal('${order.orderId}')"
                        ${refundDisabled ? 'disabled' : ''}>
                    ${refundText}
                </button>
            </div>
        `;

        return orderDiv;
    }

    getStatusText(status) {
        const statusMap = {
            'CREATE': '新创建',
            'PAY_WAIT': '等待支付',
            'PAY_SUCCESS': '支付成功',
            'DEAL_DONE': '交易完成',
            'CLOSE': '已关闭',
            'MARKET': '已成团',
            'WAIT_REFUND': '退款中'
        };
        return statusMap[status] || status;
    }

    formatTime(timeStr) {
        if (!timeStr) return '';
        const date = new Date(timeStr);
        return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
    }

    updateLoadMoreButton() {
        const loadMoreBtn = document.getElementById('loadMoreBtn');
        if (this.hasMore) {
            loadMoreBtn.style.display = 'block';
            loadMoreBtn.disabled = false;
            loadMoreBtn.textContent = '加载更多';
        } else {
            loadMoreBtn.style.display = 'none';
        }
    }

    showRefundModal(orderId) {
        this.currentRefundOrderId = orderId;
        document.getElementById('refundModal').style.display = 'flex';
    }

    hideRefundModal() {
        document.getElementById('refundModal').style.display = 'none';
        this.currentRefundOrderId = null;
    }

    async processRefund() {
        if (!this.currentRefundOrderId) return;

        this.showLoading();

        try {
            const response = await fetch(AppConfig.sPayMallUrl + '/api/v1/alipay/refund_order', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    userId: this.userId,
                    orderId: this.currentRefundOrderId
                })
            });

            const result = await response.json();

            if (result.code === '0000' && result.data && result.data.success) {
                this.showSuccess('退单申请已提交');
                this.hideRefundModal();
                this.refreshOrderList();
            } else {
                const message = result.data && result.data.message ? result.data.message : (result.info || '未知错误');
                this.showError('退单失败: ' + message);
            }
        } catch (error) {
            console.error('退单操作出错:', error);
            this.showError('网络错误，请稍后重试');
        } finally {
            this.hideLoading();
        }
    }

    refreshOrderList() {
        this.lastId = null;
        this.hasMore = true;
        document.getElementById('orderList').innerHTML = '';
        this.loadOrderList();
    }

    showLoading() {
        document.getElementById('loadingTip').style.display = 'block';
    }

    hideLoading() {
        document.getElementById('loadingTip').style.display = 'none';
    }

    showError(message) {
        alert('错误: ' + message);
    }

    showSuccess(message) {
        alert('成功: ' + message);
    }
}

let orderManager;
document.addEventListener('DOMContentLoaded', function() {
    orderManager = new OrderListManager();
});
