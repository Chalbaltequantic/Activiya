(function () {
    'use strict';

    function initializeFreightOcr() {
        if (typeof window.Swal === 'undefined') {
            console.error('SweetAlert2 is not loaded. Check the SweetAlert2 script in the parent Blade.');
            return;
        }

        const Swal = window.Swal;
        const panel = document.getElementById('freight-ocr-panel');
        if (!panel) return;
        const csrf = panel.dataset.csrf;
        const startUrl = panel.dataset.startUrl;
        const statusTemplate = panel.dataset.statusUrl;
        const retryTemplate = panel.dataset.retryUrl;
        const submitUrl = panel.dataset.submitUrl;
        const startButton = document.getElementById('startFreightOcr');
        const retryButton = document.getElementById('retryFreightOcr');
        const form = document.getElementById('freightValidationForm');
        const validationMode = document.getElementById('validationMode');
        const progressBar = document.getElementById('freightOcrProgress');
        const totals = document.getElementById('freightOcrTotals');

        if (!startButton || !retryButton || !form || !validationMode || !progressBar || !totals) {
            console.error('Freight OCR panel elements are missing.');
            return;
        }

        if (!submitUrl) {
            startButton.disabled = true;
            retryButton.disabled = true;
            totals.textContent = 'AI submission route is not configured. Manual validation remains available.';
            return;
        }
        const notice = document.getElementById('freightOcrNotice');
        const noticeMessage = document.getElementById('freightOcrMessage');
        const elapsed = document.getElementById('freightOcrElapsed');
        const spinner = document.getElementById('freightOcrSpinner');
        const approvalButtons = Array.from(form.querySelectorAll('button[type="submit"], input[type="submit"]')).filter(button => button.id !== 'validateBtn');
        const originalButtonHtml = startButton.innerHTML;
        let elapsedTimer = null;
        let startedAt = null;
        let running = false;
        let approvalStates = [];

        function updateElapsed() {
            const seconds = Math.floor((Date.now() - startedAt) / 1000);
            elapsed.textContent = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
                .map(value => String(value).padStart(2, '0')).join(':');
            noticeMessage.textContent = seconds >= 120
                ? 'Validation is still pending. If progress remains unchanged, contact the administrator.'
                : seconds >= 60 ? 'Validation is taking longer than usual. Please wait...'
                : 'AI invoice validation is in progress. Please wait...';
        }

        function beginProgress() {
            clearInterval(elapsedTimer);
            startedAt = Date.now();
            lastProgressAt = startedAt;
            progressState = null;
            running = true;
            approvalStates = approvalButtons.map(button => button.disabled);
            approvalButtons.forEach(button => button.disabled = true);
            startButton.disabled = true;
            startButton.innerHTML = '<i class="fas fa-spinner fa-spin mr-1"></i>AI Validation in Progress...';
            notice.className = 'alert alert-info mt-3 mb-2';
            notice.style.display = 'block';
            spinner.style.display = '';
            updateElapsed();
            elapsedTimer = setInterval(updateElapsed, 1000);
        }

        function endProgress(text, style = 'info') {
            if (running) updateElapsed();
            clearInterval(elapsedTimer);
            elapsedTimer = null;
            if (running) approvalButtons.forEach((button, index) => button.disabled = approvalStates[index]);
            running = false;
            startButton.disabled = false;
            startButton.innerHTML = originalButtonHtml;
            spinner.style.display = 'none';
            notice.className = 'alert alert-' + style + ' mt-3 mb-2';
            noticeMessage.textContent = text;
        }

        let batch = null;
        let timer = null;
        let completedNotice = false;
        let busy = false;
        let starting = false;
        let retrying = false;
        let submitting = false;
        let generation = 0;
        let pollFailures = 0;
        let resumePending = false;
        let lastProgressAt = 0;
        let progressState = null;
        const seen = new Map();
        const toast = Swal.mixin({
            toast: true,
            position: 'top-end',
            showConfirmButton: false,
            timer: 2200,
            timerProgressBar: true
        });

        function selected() {
            return Array.from(document.querySelectorAll('#table tbody tr[data-id]'))
                .filter(row => row.querySelector('.validate-checkbox')?.checked)
                .map(row => Number(row.dataset.id));
        }

        function icon(status) {
            if (status === 'valid') return 'success';
            if (status === 'invalid') return 'error';
            if (status === 'review_required') return 'warning';
            return 'info';
        }

        function message(value) {
            return Array.isArray(value) ? value.join('; ') : String(value || '');
        }

        document.addEventListener('freightManualValidation', function () {
            clearInterval(timer);
            timer = null;
            batch = null;
            resumePending = false;
            pollFailures = 0;
            generation++;
            seen.clear();
            progressBar.style.width = '0%';
            progressBar.textContent = '0%';
            retryButton.style.display = 'none';
            endProgress('Manual validation selected');
            notice.style.display = 'none';
            totals.textContent = 'Manual validation selected';
        });

        function render(item) {
            if (validationMode.value !== 'ai') return;
            const row = document.querySelector('#table tbody tr[data-id="' + item.billdata_id + '"]');
            if (!row || row.dataset.validationMode !== 'ai') return;

            const terminal = ['valid', 'invalid', 'review_required', 'failed'].includes(item.status);
            const valid = item.status === 'valid';
            const statusCell = row.querySelector('.status');
            const remarkInput = row.querySelector('.remark');
            const validateCheckbox = row.querySelector('.validate-checkbox');
            const submitCheckbox = row.querySelector('.submit-checkbox');
            const returnCheckbox = row.querySelector('.return-checkbox');
            const previousStatus = seen.get(item.id);
            row.dataset.ocrStatus = item.status;
            statusCell.textContent = terminal ? (valid ? 'Valid' : 'Invalid') : '';
            statusCell.className = 'status' + (terminal ? (valid ? ' text-success' : ' text-danger') : '');
            row.classList.toggle('table-danger', terminal && !valid);
            row.classList.toggle('table-success', valid);
            row.classList.remove('table-warning');
            const canReturn = ['valid', 'invalid'].includes(item.status);
            returnCheckbox.disabled = !canReturn;
            submitCheckbox.disabled = !valid;
            if (!valid) submitCheckbox.checked = false;
            if (!canReturn) returnCheckbox.checked = false;
            if (previousStatus !== item.status) {
                seen.set(item.id, item.status);
                if (terminal) {
                    validateCheckbox.checked = canReturn;
                    submitCheckbox.checked = valid;
                    returnCheckbox.checked = item.status === 'invalid';
                }
                if (terminal) {
                    remarkInput.value = message(item.remarks || item.reasons) || (valid ? 'All mandatory automated checks passed' : 'Invoice verification could not be completed.');
                } else {
                    remarkInput.value = '';
                }
            }
        }

        async function poll() {
            if (!batch || busy) return;
            busy = true;
            const polledBatch = batch;
            const polledGeneration = generation;
            const controller = new AbortController();
            const requestTimeout = setTimeout(() => controller.abort(), 15000);

            try {
                const response = await fetch(statusTemplate.replace('__BATCH__', batch), {
                    credentials: 'same-origin',
                    headers: { 'Accept': 'application/json' },
                    signal: controller.signal
                });

                if (!response.ok) throw new Error('Status request failed');

                const data = await response.json();
                if (generation !== polledGeneration || batch !== polledBatch || validationMode.value !== 'ai') return;
                pollFailures = 0;
                (data.results || []).forEach(render);

                const counts = data.counts || {};
                const state = JSON.stringify((data.results || []).map(item => [item.id, item.status, item.updated_at]));
                if (state !== progressState) {
                    progressState = state;
                    lastProgressAt = Date.now();
                }
                const percent = data.total ? Math.round(100 * data.completed / data.total) : 0;
                progressBar.style.width = percent + '%';
                progressBar.textContent = percent + '%';
                totals.textContent =
                    'Processed ' + data.completed + '/' + data.total +
                    ' | Valid ' + (counts.valid || 0) +
                    ' | Invalid ' + ((counts.invalid || 0) + (counts.review_required || 0) + (counts.failed || 0));

                if (data.finished) {
                    resumePending = false;
                    endProgress('AI validation completed.', (counts.invalid || counts.review_required || counts.failed) ? 'warning' : 'success');
                    clearInterval(timer);
                    timer = null;
                    retryButton.style.display = (counts.failed || 0) > 0 ? 'inline-block' : 'none';

                    if (!completedNotice) {
                        completedNotice = true;
                        Swal.fire({
                            icon: (counts.invalid || counts.review_required || counts.failed) ? 'warning' : 'success',
                            title: 'OCR Validation Completed',
                            text: totals.textContent + ' | Elapsed time: ' + elapsed.textContent
                        });
                    }
                } else if (Date.now() - lastProgressAt >= 12 * 60 * 1000) {
                    clearInterval(timer);
                    timer = null;
                    resumePending = true;
                    endProgress('No progress for 12 minutes. Click AI validation again to resume the existing batch.', 'warning');
                    Swal.fire('Validation still pending', 'Check the OCR service and queue worker. Background jobs have not been cancelled.', 'warning');
                }
            } catch (error) {
                if (generation !== polledGeneration || batch !== polledBatch || validationMode.value !== 'ai') return;
                console.error(error);
                pollFailures++;
                if (pollFailures >= 5) {
                    clearInterval(timer);
                    timer = null;
                    resumePending = true;
                    endProgress('Unable to retrieve validation status. Click AI validation again to resume the existing batch.', 'danger');
                    Swal.fire('Status update failed', 'Background jobs may still be running. Click AI validation again to resume status checks.', 'error');
                }
            } finally {
                clearTimeout(requestTimeout);
                busy = false;
            }
        }

        startButton.addEventListener('click', async function () {
            if (running || starting || retrying || submitting) return;
            if (resumePending && batch && validationMode.value === 'ai') {
                resumePending = false;
                pollFailures = 0;
                beginProgress();
                clearInterval(timer);
                timer = setInterval(poll, 3000);
                poll();
                return;
            }
            const ids = selected();

            if (!ids.length) {
                Swal.fire('No records selected', 'Select rows using Validate checkboxes', 'warning');
                return;
            }

            if (ids.length > 1000) {
                Swal.fire('Limit exceeded', 'Select at most 1,000 rows', 'warning');
                return;
            }

            starting = true;
            beginProgress();
            this.disabled = true;
            retryButton.disabled = true;
            const manualButton = document.getElementById('validateBtn');
            if (manualButton) manualButton.disabled = true;

            try {
                const response = await fetch(startUrl, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'X-CSRF-TOKEN': csrf
                    },
                    body: JSON.stringify({ ids: ids })
                });
                const data = await response.json();

                if (!response.ok) throw new Error(data.message || 'Cannot start batch');

                if (!data.batch_id) throw new Error('Missing OCR batch ID');
                generation++;
                batch = data.batch_id;
                validationMode.value = 'ai';
                // AI owns its own row reset; the manual script is unchanged.
                document.querySelectorAll('#table tbody tr[data-id]').forEach(row => {
                    delete row.dataset.ocrStatus;
                    delete row.dataset.validationMode;
                    row.classList.remove('table-danger', 'table-success', 'table-warning');
                    const status = row.querySelector('.status');
                    status.textContent = '';
                    status.className = 'status';
                    ['.submit-checkbox', '.return-checkbox'].forEach(selector => {
                        const cb = row.querySelector(selector);
                        cb.checked = false;
                        cb.disabled = true;
                    });
                });
                const batchIds = new Set(ids.map(String));
                document.querySelectorAll('#table tbody tr[data-id]').forEach(row => {
                    if (!batchIds.has(row.dataset.id)) return;
                    row.dataset.validationMode = 'ai';
                    row.dataset.ocrStatus = 'queued';
                    const statusCell = row.querySelector('.status');
                    statusCell.textContent = '';
                    row.querySelector('.remark').value = '';
                    statusCell.className = 'status text-warning';
                });
                retryButton.style.display = 'none';
                progressBar.style.width = '0%';
                progressBar.textContent = '0%';
                totals.textContent = 'Validating selected invoices';
                seen.clear();
                pollFailures = 0;
                resumePending = false;
                completedNotice = false;
                clearInterval(timer);
                timer = setInterval(poll, 3000);
                poll();
                toast.fire({ icon: 'success', title: 'Validating: ' + data.total + ' records' });
            } catch (error) {
                endProgress('Unable to start AI validation.', 'danger');
                Swal.fire('Unable to start OCR', error.message, 'error');
            } finally {
                starting = false;
                this.disabled = running;
                retryButton.disabled = false;
                if (manualButton) manualButton.disabled = false;
            }
        });

        retryButton.addEventListener('click', async function () {
            if (!batch || running || starting || retrying || submitting || validationMode.value !== 'ai') return;
            const retryBatch = batch;
            const retryGeneration = generation;
            retrying = true;
            beginProgress();
            this.disabled = true;
            startButton.disabled = true;
            const manualButton = document.getElementById('validateBtn');
            if (manualButton) manualButton.disabled = true;

            try {
                const response = await fetch(retryTemplate.replace('__BATCH__', batch), {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'X-CSRF-TOKEN': csrf,
                        'Accept': 'application/json'
                    }
                });

                if (!response.ok) throw new Error('Retry request failed');
                const retryResult = await response.json();
                if (generation !== retryGeneration || batch !== retryBatch || validationMode.value !== 'ai') return;

                if (!retryResult.retried) {
                    endProgress('No eligible failed records to retry. Start a new validation for changed records.', 'warning');
                    return;
                }
                completedNotice = false;
                pollFailures = 0;
                resumePending = false;
                this.style.display = 'none';
                clearInterval(timer);
                timer = setInterval(poll, 3000);
                poll();
            } catch (error) {
                if (generation === retryGeneration && batch === retryBatch && validationMode.value === 'ai') {
                    endProgress('Unable to retry AI validation.', 'danger');
                    Swal.fire('Retry failed', error.message, 'error');
                }
            } finally {
                retrying = false;
                this.disabled = false;
                startButton.disabled = running;
                if (manualButton) manualButton.disabled = false;
            }
        });

        // The shared Save button is intercepted only for AI mode.
        // Manual mode runs its original form action and original JS unchanged.
        form.addEventListener('submit', async function (event) {
            if (validationMode.value !== 'ai') return;

            event.preventDefault();
            event.stopImmediatePropagation();

            if (submitting) return;
            if (starting || retrying || running || resumePending || !batch) {
                Swal.fire('Please wait', 'AI validation is still in progress.', 'info');
                return;
            }

            const selectedRows = Array.from(document.querySelectorAll('#table tbody tr[data-id]'))
                .filter(row => row.querySelector('.validate-checkbox')?.checked);
            const rows = [];

            for (const row of selectedRows) {
                const submit = row.querySelector('.submit-checkbox');
                const returned = row.querySelector('.return-checkbox');
                const isSubmitting = submit.checked && !submit.disabled;
                const isReturning = returned.checked && !returned.disabled;

                if (row.dataset.validationMode !== 'ai' || isSubmitting === isReturning ||
                    (isSubmitting && row.dataset.ocrStatus !== 'valid') ||
                    (isReturning && !['valid', 'invalid'].includes(row.dataset.ocrStatus))) {
                    Swal.fire('OCR validation incomplete', 'Validate all selected records using AI and select either Submit or Return.', 'warning');
                    return;
                }

                rows.push({
                    id: Number(row.dataset.id),
                    action: isSubmitting ? 'submit' : 'return',
                    remark: row.querySelector('.remark').value
                });
            }

            if (!rows.length) {
                Swal.fire('No records selected', 'Select the validated records to submit or return.', 'warning');
                return;
            }

            submitting = true;
            const manualButton = document.getElementById('validateBtn');
            const buttons = [...new Set([...approvalButtons, startButton, retryButton, manualButton].filter(Boolean))];
            const buttonStates = buttons.map(button => button.disabled);
            buttons.forEach(button => button.disabled = true);
            let saved = false;

            try {
                const response = await fetch(submitUrl, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'Content-Type': 'application/json',
                        'Accept': 'application/json',
                        'X-CSRF-TOKEN': csrf
                    },
                    body: JSON.stringify({ batch_id: batch, rows: rows })
                });
                const data = await response.json();

                if (!response.ok) throw new Error(data.message || 'Unable to update AI validated records.');
                saved = true;
                await Swal.fire('Success', data.message, 'success');
                window.location.reload();
            } catch (error) {
                Swal.fire('Unable to update records', error.message, 'error');
            } finally {
                if (!saved) {
                    submitting = false;
                    buttons.forEach((button, index) => button.disabled = buttonStates[index]);
                }
            }
        }, true);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initializeFreightOcr);
    } else {
        initializeFreightOcr();
    }
})();
