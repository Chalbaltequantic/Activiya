@extends('admin.admin')
@section('bodycontent')
<style>
    .vendor-pod-table-wrap { overflow-x:auto; max-height:600px; }
    .vendor-pod-table { min-width:1150px; font-size:12px; }
    .vendor-pod-table th, .vendor-pod-table td { white-space:nowrap; vertical-align:middle!important; padding:1px!important; }
    .vendor-pod-table thead th { position:sticky; top:0; z-index:2; }
    .vendor-pod-table .camera-btn { margin-top:4px; }
    .vendor-pod-table .row-number { min-width:38px; }
    .pod-mobile-form, .pod-mobile-label { display:none; }
    .vendor-pod-table .camera-btn { display:none; }
    @media (max-width: 767.98px) {
        .pod-desktop-form, .pod-desktop-label { display:none; }
        .pod-mobile-form, .pod-mobile-label { display:block; }
        .pod-mobile-form .form-control { font-size:16px; }
        .pod-mobile-form .camera-btn { min-height:44px; }
        .pod-mobile-form .pod-submit { min-height:46px; }
        #vendorPodTabs .nav-link { font-size:13px; }
    }
    #uploadTab input[type=file] { color:transparent; }
    #uploadTab input[type=file].pod-file-selected { color:#333; }
    #uploadTab input[type=file]::file-selector-button {
        color:transparent; font-size:0; width:36px; height:32px; cursor:pointer;
        border:1px solid #ced4da; border-radius:4px; margin-right:8px;
        background:#f8f9fa url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23007bff' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M21.44 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.19 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48'/%3E%3C/svg%3E") no-repeat center / 18px;
    }
@media (min-width: 768px) {
    #uploadTab .vendor-pod-table {
        width: auto !important;
        min-width: 0 !important;
        table-layout: auto !important;
    }
    #uploadTab .vendor-pod-table th,
    #uploadTab .vendor-pod-table td {
        width: auto !important;
        min-width: 0 !important;
        padding: 6px 10px !important;
        white-space: nowrap;
        vertical-align: middle;
    }
    #uploadTab .vendor-pod-table input[type="text"] {
        width: 180px !important;
        min-width: 180px !important;
        max-width: 180px !important;
    }
    #uploadTab .vendor-pod-table .file-cell {
        width: auto !important;
        min-width: 0 !important;
        text-align: center;
    }
    #uploadTab .vendor-pod-table input[type="file"] {
        width: 48px !important;
        min-width: 0 !important;
        max-width: 48px !important;
        padding: 0 !important;
        margin: 0 !important;
    }
    #uploadTab .vendor-pod-table input[type="file"]::file-selector-button {
        margin: 0 !important;
    }
    #uploadTab .vendor-pod-table-wrap {
        overflow-x: auto;
    }
}
    @media (max-width: 767.98px) {
        #vendorPodMobileForm .pod-file-actions {
            display: flex;
            align-items: center;
            gap: 8px;
        }
        #vendorPodMobileForm .pod-file-actions input[type=file] {
            width: 44px;
            min-width: 44px;
            max-width: 44px;
            flex: 0 0 44px;
            height: 44px;
            padding: 0;
            margin: 0;
            overflow: hidden;
        }
        #vendorPodMobileForm .pod-file-actions input[type=file]::file-selector-button {
            width: 44px;
            height: 44px;
            margin: 0;
        }
        #vendorPodMobileForm .pod-file-actions .camera-btn {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            width: 44px;
            height: 44px;
            flex: 0 0 44px;
            padding: 0;
            margin: 0;
            font-size: 18px;
        }
    }
    @media (max-width: 767.98px) {
        #vendorPodMobileForm .pod-mobile-row {
            display: grid;
            grid-template-columns: minmax(0, 42%) minmax(0, 1fr);
            align-items: center;
            gap: 8px;
            margin-bottom: 10px;
        }
        #vendorPodMobileForm .pod-mobile-row > label {
            margin: 0;
            font-size: 13px;
            line-height: 1.25;
            overflow-wrap: anywhere;
        }
        #vendorPodMobileForm .pod-mobile-row > .form-control {
            width: 100%;
            min-width: 0;
            padding: 6px 8px;
        }
        #vendorPodMobileForm .pod-file-actions {
            min-width: 0;
            flex-wrap: wrap;
        }
        #vendorPodMobileForm .pod-file-status {
            font-size: 11px;
            line-height: 1.2;
            overflow-wrap: anywhere;
        }
        #vendorPodMobileForm .pod-file-status:empty {
            display: none;
        }
    }
</style>
<div class="content-header"><div class="container-fluid">
    <h1 class="m-0">{{ $pagetitle }}</h1>
</div></div>
<section class="content"><div class="container-fluid">
    @if(session('success'))<div class="alert alert-success">{{ session('success') }}</div>@endif
    @if($errors->any())<div class="alert alert-danger"><ul class="mb-0">@foreach($errors->all() as $error)<li>{{ $error }}</li>@endforeach</ul></div>@endif
    @if(session('rowErrors') && count(session('rowErrors')))
        <div class="alert alert-warning" style="max-height:220px;overflow-y:auto;">
            <strong>Rows skipped (other valid rows were saved):</strong>
            <ul class="mb-0">@foreach(session('rowErrors') as $error)<li>{{ $error }}</li>@endforeach</ul>
        </div>
    @endif
    <div class="card">
        <div class="card-header p-2">
            <ul class="nav nav-pills" id="vendorPodTabs">
                @unless($isAdmin)
                    <li class="nav-item"><a class="nav-link {{ request('tab') !== 'list' ? 'active' : '' }}" data-toggle="tab" href="#uploadTab"><span class="pod-desktop-label">Vendor POD Manual Upload (20 Rows)</span><span class="pod-mobile-label">Upload POD</span></a></li>
                @endunless
                <li class="nav-item"><a class="nav-link {{ $isAdmin || request('tab') === 'list' ? 'active' : '' }}" data-toggle="tab" href="#listTab">Uploaded POD Listing</a></li>
            </ul>
        </div>
        <div class="card-body">
            <div id="podUploadNotice" class="alert alert-info d-none" role="status" aria-live="polite">
                <div id="podUploadMessage"></div>
                <div class="progress mt-2"><div id="podUploadProgress" class="progress-bar" role="progressbar" style="width:0%" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0">0%</div></div>
            </div>
            <div class="tab-content">
                 @if(!$isAdmin)
                <div class="tab-pane {{ request('tab') !== 'list' ? 'active' : '' }}" id="uploadTab">
                    <p class="text-muted mb-2">Vendor code is automatically assigned from your login. Complete the four mandatory fields for each record. Other Document is optional. Blank or incomplete rows will be skipped; valid rows will be saved.</p>
                    <form method="POST" action="{{ route('admin.vendor-pods.store') }}" enctype="multipart/form-data" id="vendorPodBulkForm" class="pod-desktop-form">
                        @csrf
                        <div class="table-responsive-fixed border rounded shadow-sm bg-white vendor-pod-table-wrap">
                            <table class="table table-bordered table-hover vendor-pod-table mb-0" id="table" style="table-layout:auto;width:auto;">
                                <thead><tr>
                                    <th style="background:#fce4d6;color:#0070c0;">Inv No *</th>
                                    <th style="background:#fce4d6;color:#0070c0;">LR/CN No *</th>
                                    <th style="background:#ddebf7;color:#0070c0;">Attach <br>POD (front) *</th>
                                    <th style="background:#ddebf7;color:#0070c0;">Attach <br>POD (back) *</th>
                                    <th style="background:#ddebf7;color:#0070c0;">Attach <br>Other Document (Optional)</th>
                                </tr></thead>
                                <tbody>
                                    @for($i = 0; $i < 20; $i++)
                                        <tr>
                                            <td><input type="text" class="" name="data[{{ $i }}][invoice_no]" maxlength="100" placeholder="Invoice No."></td>
                                            <td><input type="text" class="" name="data[{{ $i }}][lr_no]" maxlength="100" placeholder="LR/CN No."></td>
                                            {{-- POD FRONT --}}
											<td class="file-cell">
												<input type="file" aria-label="Attach POD Front" id="pod_front_{{ $i }}" name="data[{{ $i }}][pod_front]" accept=".jpg,.jpeg,.png,.webp,.pdf,image/*,application/pdf">
											</td>

											{{-- POD BACK --}}
											<td class="file-cell">
												<input type="file" aria-label="Attach POD Back" id="pod_back_{{ $i }}" name="data[{{ $i }}][pod_back]" accept=".jpg,.jpeg,.png,.webp,.pdf,image/*,application/pdf">
											</td>

											{{-- OTHER DOCUMENT --}}
											<td class="file-cell">
												<input type="file" aria-label="Attach Other Document" id="other_document_{{ $i }}" name="data[{{ $i }}][other_document]" accept=".jpg,.jpeg,.png,.webp,.pdf,image/*,application/pdf">
											</td>
                                        </tr>
                                    @endfor
                                </tbody>
                            </table>
                        </div>
                        <div class="mt-3 d-flex align-items-center flex-wrap">
                            <button type="submit" class="btn btn-success mr-3" id="submitVendorPOD"><i class="fas fa-save mr-1"></i> Submit POD Records</button>
                            <span class="text-muted">Maximum 20 rows per submission. JPG, PNG, WEBP, PDF; Recommended 2 MB per file. Larger images are compressed on the server. PDFs must not exceed 2 MB.</span>
                        </div>
                    </form>
                    <form method="POST" action="{{ route('admin.vendor-pods.store') }}" enctype="multipart/form-data" id="vendorPodMobileForm" class="pod-mobile-form">
                        @csrf
                        <h5 class="mb-3">Upload one POD record</h5>
                        <div class="pod-mobile-row">
                            <label for="mobile_invoice">Inv No *</label>
                            <input type="text" id="mobile_invoice" name="data[0][invoice_no]" value="{{ old('data.0.invoice_no') }}" class="form-control" maxlength="100" required placeholder="Invoice No.">
                        </div>
                        <div class="pod-mobile-row">
                            <label for="mobile_lr">LR/CN No. *</label>
                            <input type="text" id="mobile_lr" name="data[0][lr_no]" value="{{ old('data.0.lr_no') }}" class="form-control" maxlength="100" required placeholder="LR/CN No.">
                        </div>
                        <div class="pod-mobile-row pod-document">
                            <label for="mobile_pod_front">POD Front *</label>
                            <div class="pod-file-actions">
                                <input type="file" id="mobile_pod_front" name="data[0][pod_front]" class="form-control-file" accept=".jpg,.jpeg,.png,.webp,.pdf" required>
                                <button type="button" class="btn btn-outline-primary camera-btn" onclick="captureVendorPodPhoto('mobile_pod_front')" title="Take Photo" aria-label="Take Photo: POD Front *">
                                    <i class="fas fa-camera" aria-hidden="true"></i>
                                </button>
                                <small class="pod-file-status text-success" id="mobile_pod_front_status" aria-live="polite"></small>
                            </div>
                        </div>
                        <div class="pod-mobile-row pod-document">
                            <label for="mobile_pod_back">POD Back *</label>
                            <div class="pod-file-actions">
                                <input type="file" id="mobile_pod_back" name="data[0][pod_back]" class="form-control-file" accept=".jpg,.jpeg,.png,.webp,.pdf" required>
                                <button type="button" class="btn btn-outline-primary camera-btn" onclick="captureVendorPodPhoto('mobile_pod_back')" title="Take Photo" aria-label="Take Photo: POD Back *">
                                    <i class="fas fa-camera" aria-hidden="true"></i>
                                </button>
                                <small class="pod-file-status text-success" id="mobile_pod_back_status" aria-live="polite"></small>
                            </div>
                        </div>
                        <div class="pod-mobile-row pod-document">
                            <label for="mobile_other_document">Other Document (Optional)</label>
                            <div class="pod-file-actions">
                                <input type="file" id="mobile_other_document" name="data[0][other_document]" class="form-control-file" accept=".jpg,.jpeg,.png,.webp,.pdf">
                                <button type="button" class="btn btn-outline-primary camera-btn" onclick="captureVendorPodPhoto('mobile_other_document')" title="Take Photo" aria-label="Take Photo: Other Document (Optional)">
                                    <i class="fas fa-camera" aria-hidden="true"></i>
                                </button>
                                <small class="pod-file-status text-success" id="mobile_other_document_status" aria-live="polite"></small>
                            </div>
                        </div>
                        <p class="small text-muted">JPG, PNG, WEBP or PDF. Recommended 2 MB per file. Larger images are compressed on the server. PDFs must not exceed 2 MB.</p>
                        <input type="hidden" name="mobile_action" value="submit">
                        <div class="row mx-n1">
                            <div class="col-5 px-1">
                                <button type="submit" data-action="submit" class="btn btn-outline-success btn-block pod-submit"><i class="fas fa-save mr-1"></i> Submit</button>
                            </div>
                            <div class="col-7 px-1">
                                <button type="submit" data-action="next" class="btn btn-success btn-block pod-submit">Submit &amp; Next <i class="fas fa-arrow-right ml-1"></i></button>
                            </div>
                        </div>
                        @if($errors->any())
                            <small class="text-muted d-block mt-2">Please select or capture your documents again before submitting.</small>
                        @endif
                    </form>
                </div>
                @endif
                <div class="tab-pane {{ $isAdmin || request('tab') === 'list' ? 'active' : '' }}" id="listTab">
                    <h5>Background upload status</h5>
                    <div class="table-responsive mb-3">
                        <table class="table table-bordered table-sm">
                            <thead><tr><th>Vendor</th><th>LR/CN</th><th>Status</th><th>Progress</th><th>Message</th></tr></thead>
                            <tbody>
                            @forelse($uploads as $upload)
                                <tr data-pod-upload="{{ $upload->id }}" data-status="{{ $upload->status }}">
                                    <td>{{ $upload->vendor_code }}</td><td>{{ $upload->lr_no }}</td>
                                    <td class="pod-status">{{ ucfirst($upload->status) }}</td>
                                    <td class="pod-progress">{{ $upload->progress }}%</td>
                                    <td class="pod-error">{{ $upload->error }}</td>
                                </tr>
                            @empty
                                <tr><td colspan="5">No background uploads yet.</td></tr>
                            @endforelse
                            </tbody>
                        </table>
                    </div>
                    {{ $uploads->links() }}
                    <h5>Completed POD records</h5>
                    <form method="GET" action="{{ route('admin.vendor-pods.index') }}" class="form-inline mb-3">
                        <input type="hidden" name="tab" value="list">
                        <input type="text" name="search" value="{{ request('search') }}" class="form-control form-control-sm mr-2 mb-2" placeholder="Invoice / LR number">
                        @if($isAdmin)
                            <input type="text" name="vendor_code" value="{{ request('vendor_code') }}" class="form-control form-control-sm mr-2 mb-2" placeholder="Vendor code">
                        @endif
                        <button type="submit" class="btn btn-sm btn-primary mb-2 mr-2">Search</button>
                        <a class="btn btn-sm btn-secondary mb-2" href="{{ route('admin.vendor-pods.index', ['tab'=>'list']) }}">Reset</a>
                    </form>
                    <div class="table-responsive vendor-pod-table-wrap">
                        <table class="table table-bordered table-hover vendor-pod-table">
                            <thead><tr>
                                <th style="background:#fce4d6;color:#0070c0;">#</th>
                                <th style="background:#fce4d6;color:#0070c0;">Vendor Code</th>
                                <th style="background:#fce4d6;color:#0070c0;">Invoice Number</th>
                                <th style="background:#fce4d6;color:#0070c0;">LR/CN No</th>
                                <th style="background:#ddebf7;color:#0070c0;">POD Front</th>
                                <th style="background:#ddebf7;color:#0070c0;">POD Back</th>
                                <th style="background:#ddebf7;color:#0070c0;">Other Document</th>
                                <th style="background:#ddebf7;color:#0070c0;">Uploaded On</th>
                                @if($isAdmin)<th style="background:#ddebf7;color:#0070c0;">Action</th>@endif
                            </tr></thead>
                            <tbody>
                            @forelse($entries as $entry)
                                <tr>
                                    <td>{{ $entries->firstItem() + $loop->index }}</td>
                                    <td>{{ $entry->vendor_code }}</td>
                                    <td>{{ $entry->invoice_no }}</td>
                                    <td>{{ $entry->lr_no }}</td>
																	   
									{{-- POD Front --}}
									<td>
										@if($entry->pod_front_path)
											<button type="button" data-url="{{ route('admin.vendor-pods.file', [$entry->id, 'front']) }}" class="btn btn-sm btn-primary pod-preview-link" data-title="POD Front">
												<i class="fas fa-eye"></i> Front
											</button>
										@else
											-
										@endif
									</td>

									{{-- POD Back --}}
									<td>
										@if($entry->pod_back_path)
											<button type="button" data-url="{{ route('admin.vendor-pods.file', [$entry->id, 'back']) }}" class="btn btn-sm btn-primary pod-preview-link" data-title="POD Back">
												<i class="fas fa-eye"></i> Back
											</button>
										@else
											-
										@endif
									</td>

									{{-- Other Document --}}
									<td>
										@if($entry->other_document_path)
											<button type="button" data-url="{{ route('admin.vendor-pods.file', [$entry->id, 'other']) }}" class="btn btn-sm btn-primary pod-preview-link" data-title="Other Document">
												<i class="fas fa-eye"></i> Other
											</button>
										@else
											-
										@endif
									</td>

                                    <td>{{ optional($entry->created_at)->format('d/m/Y H:i') }}</td>
                                    @if($isAdmin)
                                        <td>
                                            <button type="button" class="btn btn-sm btn-primary" data-toggle="modal" data-target="#editPod{{ $entry->id }}">Edit</button>
                                            <form method="POST" action="{{ route('admin.vendor-pods.destroy', $entry->id) }}" style="display:inline;" onsubmit="return confirm('Delete this POD? This LR will remain blocked from re-upload.');">
                                                @csrf @method('DELETE')
                                                <button type="submit" class="btn btn-sm btn-danger">Delete</button>
                                            </form>
                                        </td>
                                    @endif
                                </tr>
                            @empty
                                <tr><td colspan="{{ $isAdmin ? 9 : 8 }}" class="text-center">No POD records found.</td></tr>
                            @endforelse
                            </tbody>
                        </table>
                    </div>
                    {{ $entries->links() }}
                </div>
            </div>
        </div>
    </div>
    @if($isAdmin)
        @foreach($entries as $entry)
            <div class="modal fade" id="editPod{{ $entry->id }}" tabindex="-1" role="dialog" aria-hidden="true">
                <div class="modal-dialog modal-lg" role="document"><div class="modal-content">
                    <form method="POST" action="{{ route('admin.vendor-pods.update', $entry->id) }}" enctype="multipart/form-data">
                        @csrf @method('PUT')
                        <div class="modal-header"><h5 class="modal-title">Edit POD — LR {{ $entry->lr_no }}</h5><button type="button" class="close" data-dismiss="modal"><span>&times;</span></button></div>
                        <div class="modal-body">
                            <div class="form-group"><label>Vendor Code</label><input class="form-control" value="{{ $entry->vendor_code }}" readonly></div>
                            <div class="form-group"><label>Invoice Number *</label><input class="form-control" name="invoice_no" value="{{ $entry->invoice_no }}" required maxlength="100"></div>
                            <div class="form-group"><label>LR/CN No. (locked to prevent duplicates)</label><input class="form-control" value="{{ $entry->lr_no }}" readonly></div>
                            @foreach(['pod_front'=>'POD Front', 'pod_back'=>'POD Back', 'other_document'=>'Other Document'] as $field=>$label)
                                <div class="form-group"><label>Replace {{ $label }}</label><input type="file" class="form-control-file" name="{{ $field }}" accept=".jpg,.jpeg,.png,.webp,.pdf,image/*,application/pdf"></div>
                            @endforeach
                        </div>
                        <div class="modal-footer"><button type="button" class="btn btn-secondary" data-dismiss="modal">Cancel</button><button type="submit" class="btn btn-primary">Save Changes</button></div>
                    </form>
                </div></div>
            </div>
        @endforeach
    @endif
</div></section>
<script>
function captureVendorPodPhoto(inputId) {
    var target = document.getElementById(inputId);
    if (!target) return;
    var camera = document.createElement('input');
    camera.type = 'file';
    camera.accept = 'image/jpeg,image/png,image/webp';
    camera.setAttribute('capture', 'environment');
    camera.onchange = function () {
        if (!camera.files || !camera.files.length) return;
        try {
            var transfer = new DataTransfer();
            transfer.items.add(camera.files[0]);
            target.files = transfer.files;
            target.dispatchEvent(new Event('change', { bubbles: true }));
        } catch (error) {
            alert('Camera transfer is not supported by this browser. Please use the attachment icon to select your photo.');
        }
    };
    camera.click();
}
(function () {
    var bulk = document.getElementById('vendorPodBulkForm');
    var mobile = document.getElementById('vendorPodMobileForm');
    var notice = document.getElementById('podUploadNotice');
    var message = document.getElementById('podUploadMessage');
    var bar = document.getElementById('podUploadProgress');
    var busy = false;
    function show(text, percent, error) {
        notice.classList.remove('d-none', 'alert-info', 'alert-danger');
        notice.classList.add(error ? 'alert-danger' : 'alert-info');
        message.textContent = text;
        bar.style.width = percent + '%';
        bar.textContent = percent + '%';
        bar.setAttribute('aria-valuenow', percent);
    }
    function lock(value) {
        busy = value;
        [bulk, mobile].filter(Boolean).forEach(function (form) {
            form.querySelectorAll('input, button').forEach(function (el) { el.disabled = value; });
        });
    }
    window.addEventListener('beforeunload', function (event) {
        if (busy) { event.preventDefault(); event.returnValue = ''; }
    });
    [bulk, mobile].filter(Boolean).forEach(function (form) {
        form.querySelectorAll('input[type=file]').forEach(function (input) {
            input.addEventListener('change', function () {
                var status = document.getElementById(input.id + '_status');
                input.classList.toggle('pod-file-selected', input.files.length > 0);
                if (status) status.textContent = input.files.length ? 'Photo/document attached' : '';
            });
        });
        form.addEventListener('submit', function (event) {
            event.preventDefault();
            if (busy) return;
            var hasData = Array.from(form.querySelectorAll('input:not([type=hidden])')).some(function (input) {
                return input.type === 'file' ? input.files.length > 0 : input.value.trim() !== '';
            });
            if (!hasData) { alert('Please enter at least one POD record.'); return; }
            var next = form === mobile && event.submitter && event.submitter.dataset.action === 'next';
            if (form === mobile) form.elements.mobile_action.value = next ? 'next' : 'submit';
            var data = new FormData(form);
            lock(true);
            show('Uploading POD documents. Please wait...', 0, false);
            var xhr = new XMLHttpRequest();
            xhr.open('POST', form.action);
            xhr.setRequestHeader('Accept', 'application/json');
            xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
            xhr.upload.onprogress = function (e) {
                if (e.lengthComputable) show('Uploading POD documents. Please wait...', Math.round(e.loaded * 100 / e.total), false);
            };
            xhr.upload.onload = function () { show('Transfer complete. Waiting for server acceptance...', 100, false); };
            xhr.onload = function () {
                lock(false);
                var result;
                try { result = JSON.parse(xhr.responseText); } catch (e) { show('Server response unavailable. Check listing before retrying (HTTP '+xhr.status+').', 0, true); return; }
                var errors = Array.isArray(result.errors) ? result.errors : Object.values(result.errors || {}).flat();
                if (xhr.status !== 202) { show([result.message || 'Upload failed.'].concat(errors).join(' '), 0, true); return; }
                show([result.message].concat(errors).join(' '), 100, false);
                if (!errors.length) {
                    form.reset();
                    form.querySelectorAll('input[type=file]').forEach(function (input) { input.dispatchEvent(new Event('change')); });
                }
                if (form === mobile && !next && !errors.length) window.location.href = @json(route('admin.vendor-pods.index', ['tab'=>'list']));
                else if (errors.length) message.textContent += ' Check listing before resubmitting accepted rows.';
                else message.textContent += ' You may upload the next POD now.';
            };
            xhr.onerror = xhr.onabort = xhr.ontimeout = function () { lock(false); show('Connection interrupted. Check listing before retrying.', 0, true); };
            xhr.send(data);
        });
    });
    var polling = false;
    async function refreshStatuses() {
        if (polling) return;
        var rows = Array.from(document.querySelectorAll('[data-pod-upload]')).filter(function (row) { return ['pending','processing'].includes(row.dataset.status); });
        if (!rows.length) return;
        polling = true;
        try {
            var params = new URLSearchParams();
            rows.forEach(function (row) { params.append('ids[]', row.dataset.podUpload); });
            var response = await fetch(@json(route('admin.vendor-pods.status')) + '?' + params.toString(), {headers:{Accept:'application/json'},cache:'no-store'});
            if (!response.ok) return;
            var results = await response.json();
            results.forEach(function (item) {
                var row = rows.find(function (r) { return r.dataset.podUpload === String(item.id); });
                if (!row) return;
                row.dataset.status = item.status;
                row.querySelector('.pod-status').textContent = item.status;
                row.querySelector('.pod-progress').textContent = item.progress + '%';
                row.querySelector('.pod-error').textContent = item.error || (item.status === 'completed' ? 'Saved. Refresh listing to view documents.' : '');
            });
        } catch (e) { /* Retry on the next poll. */ }
        finally { polling = false; }
    }
    setInterval(refreshStatuses, 3000);
    if (window.jQuery) window.jQuery('a[href="#listTab"]').on('show.bs.tab', function (event) {
        if (busy) { event.preventDefault(); return; }
        window.location.href = @json(route('admin.vendor-pods.index', ['tab'=>'list']));
    });
})();
</script>

<style>
#podPreviewModal .modal-dialog { max-width:1000px; }
#podPreviewModal .modal-content { height:88vh; }
#podPreviewModal .modal-body { overflow:auto; min-height:0; background:#f3f4f6; }
#podPreviewModal .pod-preview-image { display:block; max-width:100%; margin:auto; }
#podPreviewModal iframe { width:100%; height:100%; min-height:240px; border:0; }
#podPreviewModal .modal-footer { flex-wrap:wrap; }
@media (max-width:767.98px) {
    #podPreviewModal .modal-dialog { margin:0; max-width:none; }
    #podPreviewModal .modal-content { height:100vh; height:100dvh; border-radius:0; }
    #podPreviewModal .modal-footer { justify-content:center; padding:8px; }
}
@media (min-width:768px) {
    #uploadTab .vendor-pod-table input[type=file] { color:transparent!important; font-size:0!important; }
    #uploadTab .vendor-pod-table .pod-file-name { display:block; max-width:140px; margin:3px auto 0; font-size:10px; line-height:14px; color:#198754; white-space:normal; overflow-wrap:anywhere; text-align:center; }
    #uploadTab .vendor-pod-table .pod-file-name:empty { display:none; }
}
</style>
<div class="modal fade" id="podPreviewModal" tabindex="-1" role="dialog" aria-labelledby="podPreviewTitle" aria-hidden="true">
    <div class="modal-dialog modal-lg" role="document">
        <div class="modal-content">
            <div class="modal-header">
                <h5 class="modal-title" id="podPreviewTitle">Document Preview</h5>
                <button type="button" class="close" data-dismiss="modal" aria-label="Close"><span aria-hidden="true">&times;</span></button>
            </div>
            <div class="modal-body" id="podPreviewBody" aria-live="polite"></div>
            <div class="modal-footer">
                <button type="button" class="btn btn-outline-secondary btn-sm pod-image-control" data-preview-action="in" aria-label="Zoom in"><i class="fas fa-search-plus"></i></button>
                <button type="button" class="btn btn-outline-secondary btn-sm pod-image-control" data-preview-action="out" aria-label="Zoom out"><i class="fas fa-search-minus"></i></button>
                <button type="button" class="btn btn-outline-secondary btn-sm pod-image-control" data-preview-action="rotate" aria-label="Rotate"><i class="fas fa-redo"></i></button>
                <a id="podPreviewDownload" class="btn btn-primary btn-sm" download>Download</a>
                <a id="podPreviewOpen" class="btn btn-outline-primary btn-sm" target="_blank" rel="noopener">Open externally</a>
                <button type="button" class="btn btn-secondary btn-sm" data-dismiss="modal">Close</button>
            </div>
        </div>
    </div>
</div>
<script>
(function () {
    var bulk = document.getElementById('vendorPodBulkForm');
    if (bulk) bulk.querySelectorAll('input[type=file]').forEach(function (input) {
        var name = document.createElement('small');
        name.className = 'pod-file-name';
        input.insertAdjacentElement('afterend', name);
        function update() {
            name.textContent = input.files.length ? input.files[0].name : '';
            name.title = name.textContent;
        }
        input.addEventListener('change', update);
        bulk.addEventListener('reset', function () { setTimeout(update, 0); });
        update();
    });
    function initPodPreview() {
        if (!window.jQuery || !window.jQuery.fn.modal) {
            document.addEventListener('click', function (event) {
                if (event.target.closest('.pod-preview-link')) alert('Document preview could not initialize. Please refresh the page.');
            });
            return;
        }
        var modal = jQuery('#podPreviewModal');
        var body = document.getElementById('podPreviewBody');
        var download = document.getElementById('podPreviewDownload');
        var external = document.getElementById('podPreviewOpen');
        var controls = modal.find('.pod-image-control');
        var request, objectUrl, source, canvas, zoom = 1, rotation = 0;
        function clear() {
            if (request) request.abort();
            request = null;
            body.replaceChildren();
            if (objectUrl) URL.revokeObjectURL(objectUrl);
            objectUrl = null;
            source = canvas = null;
            controls.prop('disabled', true);
            download.removeAttribute('href');
            external.removeAttribute('href');
        }
        function draw() {
            if (!source || !canvas) return;
            var swap = rotation % 180 !== 0;
            var w = source.naturalWidth, h = source.naturalHeight;
            var fit = Math.min(1, Math.max(1, body.clientWidth - 40) / (swap ? h : w));
            var scale = fit * zoom;
            canvas.width = swap ? h : w;
            canvas.height = swap ? w : h;
            canvas.style.width = Math.round(canvas.width * scale) + 'px';
            canvas.style.maxWidth = 'none';
            var ctx = canvas.getContext('2d');
            ctx.translate(canvas.width / 2, canvas.height / 2);
            ctx.rotate(rotation * Math.PI / 180);
            ctx.drawImage(source, -w / 2, -h / 2);
        }
        jQuery(document).on('click', '.pod-preview-link', async function (event) {
            event.preventDefault();
            clear();
            zoom = 1; rotation = 0;
            var url = this.dataset.url;
            document.getElementById('podPreviewTitle').textContent = this.dataset.title;
            external.href = url;
            body.textContent = 'Loading document...';
            modal.modal('show');
            var current = new AbortController();
            request = current;
            try {
                var response = await fetch(url, {credentials:'same-origin', signal:current.signal, cache:'no-store'});
                if (!response.ok) throw new Error('Document unavailable');
                var blob = await response.blob();
                if (request !== current) return;
                var type = blob.type.split(';')[0].toLowerCase();
                if (!['image/jpeg','image/png','image/webp','application/pdf'].includes(type)) throw new Error('Unsupported preview format');
                objectUrl = URL.createObjectURL(blob);
                download.href = objectUrl;
                var ext = {'image/jpeg':'jpg','image/png':'png','image/webp':'webp','application/pdf':'pdf'}[type];
                download.download = this.dataset.title.replace(/[^a-z0-9]+/gi, '-') + '.' + ext;
                body.replaceChildren();
                if (type === 'application/pdf') {
                    var note = document.createElement('p');
                    note.className = 'small text-muted';
                    note.textContent = 'If the PDF is not displayed correctly, use Open externally or Download.';
                    var frame = document.createElement('iframe');
                    frame.title = 'PDF document preview';
                    frame.src = objectUrl;
                    body.append(note, frame);
                } else {
                    var img = new Image();
                    img.onload = function () {
                        if (request !== current) return;
                        source = img;
                        canvas = document.createElement('canvas');
                        canvas.className = 'pod-preview-image';
                        canvas.setAttribute('aria-label', 'Document image preview');
                        body.appendChild(canvas);
                        draw();
                        controls.prop('disabled', false);
                    };
                    img.onerror = function () { if (request === current) body.textContent = 'Unable to display image. Use Open externally.'; };
                    img.src = objectUrl;
                }
            } catch (error) {
                if (request === current && error.name !== 'AbortError') body.textContent = 'Unable to preview this document. Use Open externally.';
            }
        });
        controls.on('click', function () {
            if (!source) return;
            var action = this.dataset.previewAction;
            if (action === 'in') zoom = Math.min(4, zoom * 1.25);
            if (action === 'out') zoom = Math.max(0.5, zoom / 1.25);
            if (action === 'rotate') rotation = (rotation + 90) % 360;
            draw();
        });
        modal.on('shown.bs.modal', draw);
        modal.on('hidden.bs.modal', clear);
        window.addEventListener('resize', draw);
    }
    if (document.readyState === 'complete') initPodPreview();
    else window.addEventListener('load', initPodPreview, {once:true});
})();
</script>
@endsection
