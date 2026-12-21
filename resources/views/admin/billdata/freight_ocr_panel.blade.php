<div class="card card-outline card-info mt-3" id="freight-ocr-panel"
    data-csrf="{{ csrf_token() }}"
    data-start-url="{{ route('admin.freight-ocr.start') }}"
    data-status-url="{{ route('admin.freight-ocr.status', ['batch' => '__BATCH__']) }}"
    data-retry-url="{{ route('admin.freight-ocr.retry', ['batch' => '__BATCH__']) }}"
    data-submit-url="{{ \Illuminate\Support\Facades\Route::has('admin.freight-ocr.submit') ? route('admin.freight-ocr.submit') : '' }}">
    <div class="card-header">
        <strong>Asynchronous Invoice AI Validation</strong>
    </div>
    <div class="card-body">
        <button type="button" class="btn btn-info" id="startFreightOcr"><i class="fas fa-robot"></i>Validate Selected Invoices with AI</button>
        <button type="button" class="btn btn-outline-warning" id="retryFreightOcr" style="display:none">Retry Failed </button>
        <div id="freightOcrNotice" class="alert alert-info mt-3 mb-2" role="status" style="display:none">
            <i id="freightOcrSpinner" class="fas fa-spinner fa-spin mr-2"></i><strong id="freightOcrMessage"></strong>
            <div class="mt-1">Elapsed time: <strong id="freightOcrElapsed">00:00:00</strong></div>
        </div>
        <div class="progress mt-3" style="height:22px">
            <div class="progress-bar" id="freightOcrProgress" style="width:0%">0%</div>
        </div>
        <div class="mt-2" id="freightOcrTotals">No batch started</div>
    </div>
</div>
<script src="{{ asset('js/freight-ocr.js') }}?v=305" defer></script>
