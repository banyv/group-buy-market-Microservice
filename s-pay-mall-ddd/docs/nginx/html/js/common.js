const AppConfig = {
    sPayMallUrl: "http://127.0.0.1:8080",
    groupBuyMarketUrl: "http://127.0.0.1:8091",
    goodsId: "9890001"
};

const AppUtils = {
    getCookie: function(name) {
        const value = `; ${document.cookie}`;
        const parts = value.split(`; ${name}=`);
        if (parts.length === 2) return decodeURIComponent(parts.pop().split(';').shift());
        return null;
    },

    getCurrentUserId: function() {
        const userId = this.getCookie("loginToken");
        if (!userId) {
            window.location.href = "login.html";
            return null;
        }
        return userId;
    },

    obfuscateUserId: function(userId) {
        if (!userId || userId.length <= 4) {
            return userId || "";
        }
        const start = userId.slice(0, 2);
        const end = userId.slice(-2);
        const middle = '*'.repeat(userId.length - 4);
        return `${start}${middle}${end}`;
    },

    getUserIdFromUrl: function() {
        const urlParams = new URLSearchParams(window.location.search);
        return urlParams.get('userId') || this.getCurrentUserId();
    }
};

window.AppConfig = AppConfig;
window.AppUtils = AppUtils;
window.getCookie = AppUtils.getCookie.bind(AppUtils);
window.obfuscateUserId = AppUtils.obfuscateUserId.bind(AppUtils);
