document.addEventListener('DOMContentLoaded', function() {
    initTestCallback();
});

function initTestCallback() {
    const testBtn = document.getElementById('testBtn');
    const outTradeNoInput = document.getElementById('outTradeNo');

    testBtn.addEventListener('click', function() {
        const outTradeNo = outTradeNoInput.value.trim();

        if (!outTradeNo) {
            showError('Please enter outTradeNo');
            return;
        }

        if (outTradeNo.length < 6) {
            showError('Invalid outTradeNo');
            return;
        }

        executeTestCallback(outTradeNo);
    });

    outTradeNoInput.addEventListener('keypress', function(event) {
        if (event.key === 'Enter') {
            testBtn.click();
        }
    });
}

function executeTestCallback(outTradeNo) {
    const testBtn = document.getElementById('testBtn');
    const btnText = testBtn.querySelector('.btn-text');
    const loading = testBtn.querySelector('.loading');
    const resultSection = document.getElementById('resultSection');

    testBtn.disabled = true;
    btnText.style.display = 'none';
    loading.style.display = 'inline-block';
    resultSection.style.display = 'none';
    resultSection.className = 'result-section';

    const apiUrl = `${getApiBaseUrl()}/api/v1/alipay/active_pay_notify`;

    fetch(apiUrl, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/x-www-form-urlencoded'
        },
        body: `outTradeNo=${encodeURIComponent(outTradeNo)}`
    })
        .then(response => {
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}: ${response.statusText}`);
            }
            return response.json();
        })
        .then(data => {
            showResult(data, data.code === '0000');
        })
        .catch(error => {
            showResult({
                code: 'ERROR',
                info: 'Request failed',
                data: error.message
            }, false);
        })
        .finally(() => {
            testBtn.disabled = false;
            btnText.style.display = 'inline-block';
            loading.style.display = 'none';
        });
}

function showResult(data, isSuccess) {
    const resultSection = document.getElementById('resultSection');
    const resultContent = document.getElementById('resultContent');

    let resultText = '';
    if (isSuccess) {
        resultText += 'Test success\n\n';
        resultSection.className = 'result-section result-success';
    } else {
        resultText += 'Test failed\n\n';
        resultSection.className = 'result-section result-error';
    }

    resultText += `code: ${data.code || 'ERROR'}\n`;
    resultText += `info: ${data.info || ''}\n`;
    resultText += `data: ${data.data || ''}\n`;

    resultContent.textContent = resultText;
    resultSection.style.display = 'block';
    resultSection.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function showError(message) {
    const resultSection = document.getElementById('resultSection');
    const resultContent = document.getElementById('resultContent');

    resultContent.textContent = message;
    resultSection.className = 'result-section result-error';
    resultSection.style.display = 'block';
}

function getApiBaseUrl() {
    if (window.AppConfig && window.AppConfig.sPayMallUrl) {
        return window.AppConfig.sPayMallUrl;
    }
    return 'http://127.0.0.1:8080';
}
