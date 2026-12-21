// Dependency-free AJAX routing and manual isolation smoke test (Node.js).
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function element(extra = {}) {
    const handlers = {};
    return {
        disabled: false, checked: false, value: '', dataset: {}, style: {},
        classList: { add() {}, remove() {}, toggle() {} },
        textContent: '', className: '', innerHTML: '',
        handlers,
        addEventListener(name, listener, capture) { handlers[name] = { listener, capture }; },
        ...extra
    };
}

(async () => {
    const calls = [];
    const controls = {
        '.validate-checkbox': element({ checked: true }),
        '.submit-checkbox': element({ disabled: true }),
        '.return-checkbox': element({ disabled: true }),
        '.status': element(), '.remark': element()
    };
    const row = element({ dataset: { id: '42' }, querySelector: name => controls[name] });
    const save = element();
    const els = {
        'freight-ocr-panel': element({ dataset: {
            csrf: 'test-csrf', startUrl: '/ai/start', statusUrl: '/ai/status/__BATCH__',
            retryUrl: '/ai/retry/__BATCH__', submitUrl: '/ai/submit'
        }}),
        startFreightOcr: element(), retryFreightOcr: element(),
        freightValidationForm: element({ action: '/manual/store', querySelectorAll: () => [save] }),
        validationMode: element({ value: 'manual' }),
        freightOcrProgress: element(), freightOcrTotals: element(), freightOcrNotice: element(),
        freightOcrMessage: element(), freightOcrElapsed: element(), freightOcrSpinner: element(),
        validateBtn: element()
    };
    let reloads = 0;
    const button = els.startFreightOcr;
    const context = {
        document: {
            readyState: 'complete',
            getElementById: id => els[id],
            querySelectorAll: () => [row],
            querySelector: () => row,
            addEventListener() {}
        },
        window: {
            Swal: { fire: async () => ({}), mixin: () => ({ fire() {} }) },
            location: { reload() { reloads++; } }
        },
        console, AbortController,
        setInterval: () => 1, clearInterval() {}, setTimeout: () => 1, clearTimeout() {},
        fetch: async (url, options) => {
            calls.push({ url, options });
            const data = url === '/ai/start' ? { batch_id: 7, total: 1 } :
                url === '/ai/status/7' ? {
                    total: 1, completed: 1, finished: true, counts: { valid: 1 },
                    results: [{ id: 10, billdata_id: 42, status: 'valid', remarks: 'Taxable amount matched' }]
                } : { message: 'Records updated successfully.' };
            return { ok: true, json: async () => data };
        }
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../public/js/freight-ocr.js'), 'utf8'), context);
    const submit = els.freightValidationForm.handlers.submit;
    assert.equal(submit.capture, true);
    function event() {
        return { blocked: false, stopped: false, preventDefault() { this.blocked = true; },
            stopImmediatePropagation() { this.stopped = true; } };
    }
    const manual = event();
    await submit.listener(manual);
    assert.equal(manual.blocked, false);
    assert.equal(manual.stopped, false);
    assert.equal(calls.length, 0);
    assert.equal(els.freightValidationForm.action, '/manual/store');

    await button.handlers.click.listener.call(button);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(els.validationMode.value, 'ai');
    assert.equal(row.dataset.ocrStatus, 'valid');
    assert.equal(controls['.submit-checkbox'].checked, true);

    // Trying both actions must not call the submission endpoint.
    controls['.return-checkbox'].checked = true;
    const invalid = event();
    await submit.listener(invalid);
    assert.equal(invalid.blocked, true);
    assert.equal(invalid.stopped, true);
    assert.equal(calls.filter(call => call.url === '/ai/submit').length, 0);
    controls['.return-checkbox'].checked = false;

    const ai = event();
    await submit.listener(ai);
    assert.equal(ai.blocked, true);
    assert.equal(ai.stopped, true);
    const requests = calls.filter(call => call.url === '/ai/submit');
    assert.equal(requests.length, 1);
    assert.deepEqual(JSON.parse(requests[0].options.body), {
        batch_id: 7, rows: [{ id: 42, action: 'submit', remark: 'Taxable amount matched' }]
    });
    assert.equal(requests[0].options.headers['X-CSRF-TOKEN'], 'test-csrf');
    assert.equal(reloads, 1);
    assert.equal(els.freightValidationForm.action, '/manual/store');
    console.log('AI start/status/submit AJAX and manual isolation smoke test passed.');
})().catch(error => { console.error(error); process.exitCode = 1; });
