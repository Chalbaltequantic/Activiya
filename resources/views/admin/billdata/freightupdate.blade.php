@extends('admin.admin')
@section('bodycontent')
 <style>
    .table-responsive-fixed {
      overflow-x: auto;
      position: relative;
    }

    table {
      min-width: max-content;
      font-size: 12px;
    }

    .consign-data-table th, .consign-data-table td {
      white-space: nowrap;
      vertical-align: middle;
    }

    .consign-data-table thead th {
      position: sticky;
      top: 0;
      background: #f8f9fa;
    }

    .consign-data-table .table th, .consign-data-table .table td {
      padding: 5px 10px;
    }

    /* Sticky columns */
    .sticky-col-1 {
      position: sticky;
      left: 0;
      background: #fff;
      z-index: 99;
    }

    .sticky-col-2 {
      position: sticky;
      left: 125px; /* Adjust based on col-1 width */
      background: #fff;
      z-index: 99;
    }
.sticky-col-3 {
      position: sticky;
      left: 250px; /* Adjust based on col-1 width */
      background: #fff;
      z-index: 99;
    }
 .sticky-col-4 {
      position: sticky;
      left: 340px; /* Adjust based on col-1 width */
      background: #fff;
      z-index: 99;
    }
 .sticky-col-5 {
      position: sticky;
      left: 420px; /* Adjust based on col-1 width */
      background: #fff;
      z-index: 99;
    }

    /* Column widths */
    .col-width {
      min-width: 100px;
    }

    @media (max-width: 768px) {
      .col-width {
        min-width: 90px;
      }

     
    }
	
.table-container {
    max-height: 400px;   /* Set your desired table height */
    overflow-y: auto;
    border: 1px solid #ccc;
}

#input-table {
    border-collapse: collapse;
    width: 100%;
    min-width: 1200px; /* Optional: ensures columns don't shrink too much */
}

#input-table th,
#input-table td {
    min-width: 50px;
    padding: 2px;
    border: 0.5px solid #ccc;
    background: #fff;
    text-align: left;
}

#table th {
    position: sticky;
    top: 0;
    z-index: 2;
}	
	
  </style>
<!-- Content Header (Page header) -->
    <div class="content-header">
      <div class="container-fluid">
        <div class="row mb-2">
          <div class="col-sm-6">
            <h1 class="m-0">V_Freight Bills Update</h1>
          </div><!-- /.col -->
          <div class="col-sm-6">
            <ol class="breadcrumb float-sm-right">
             <li class="breadcrumb-item"><a href="/admin/dashboard">Dashboard</a></li>
             <li class="breadcrumb-item active">V_Freight Bills Update </li>
				
            </ol>
          </div><!-- /.col -->
        </div><!-- /.row -->
      </div><!-- /.container-fluid -->
    </div>
    <!-- /.content-header -->

    <!-- Main content -->
    <div class="content">
      <div class="container-fluid">
        <div class="row">
          <div class="col-lg-12">
            <div class="card">
					
                @php
                    $mismatches = (array) session('mismatches', []);
                    $dateErrors = (array) session('dateErrors', []);
                    $saveErrors = (array) session('saveErrors', []);
                    $fileErrors = (array) session('fileErrors', []);
                @endphp
				@if(session('invoiceErrors') && count(session('invoiceErrors')) > 0)
				<div class="alert alert-danger">
					<strong>
						<i class="fas fa-exclamation-triangle"></i>
						Duplicate Freight Invoice Number
					</strong>
					<ul class="mb-0 mt-2">
						@foreach(session('invoiceErrors') as $error)
							<li>
								Order Ref No: <strong>{{ $error['order_ref_no'] }}</strong> |
								LR No: <strong>{{ $error['lr_no'] }}</strong> |
								Invoice No: <strong>{{ $error['invoice_no'] }}</strong>
								already exists against LR No:
								<strong>{{ $error['existing_lr_no'] }}</strong>.
							</li>
						@endforeach
					</ul>
				</div>
			@endif

                @if(count($mismatches) || count($dateErrors) || count($saveErrors) || count($fileErrors) || $errors->any())
                    <div class="alert alert-danger alert-dismissible fade show mb-2" role="alert" style="max-height: 300px; overflow-y: auto;">
                        <strong>Some freight records could not be updated:</strong>
                        <ul class="mb-0 mt-2">
                            @foreach($mismatches as $item)
                                <li>Amount mismatch for Ref No: {{ $item['order_ref_no'] ?? 'N/A' }} (Entered: {{ $item['entered']  ?? 'N/A' }})</li>
                            @endforeach
                            @foreach($dateErrors as $item)
                                <li>Invalid invoice date for LR No: {{ $item['lr_no'] ?? 'N/A' }} / Ref No: {{ $item['order_ref_no'] ?? 'N/A' }} (Entered: {{ $item['entered'] ?: 'Empty' }}, Expected: {{ $item['expected'] ?? 'dd/mm/yyyy' }})</li>
                            @endforeach
                            @foreach($saveErrors as $saveError)
                                <li>{{ $saveError }}</li>
                            @endforeach
                            @foreach($fileErrors as $fileError)
                                <li>{{ is_array($fileError) ? implode(', ', $fileError) : $fileError }}</li>
                            @endforeach
                            @foreach($errors->all() as $error)
                                <li>{{ $error }}</li>
                            @endforeach
                        </ul>
                        <button type="button" class="close" data-dismiss="alert" aria-label="Close"><span aria-hidden="true">&times;</span></button>
                    </div>
                @endif

                @if(session('success'))
                    <div class="alert alert-success alert-dismissible fade show mb-2" role="alert">
                        {{ session('success') }}
                        <button type="button" class="close" data-dismiss="alert" aria-label="Close"><span aria-hidden="true">&times;</span></button>
                    </div>
                @endif
				
				@if(session('invoiceErrors') && count(session('invoiceErrors')) > 0)
					<div class="alert alert-danger">
						<strong>
							<i class="fas fa-exclamation-triangle"></i>
							Duplicate Freight Invoice Number
						</strong>
						<ul class="mb-0 mt-2">
							@foreach(session('invoiceErrors') as $error)
								<li>
									Order Ref No: <strong>{{ $error['order_ref_no'] }}</strong> |
									LR No: <strong>{{ $error['lr_no'] }}</strong> |
									Invoice No: <strong>{{ $error['invoice_no'] }}</strong>
									already exists against LR No:
									<strong>{{ $error['existing_lr_no'] }}</strong>.
								</li>
							@endforeach
						</ul>
					</div>
				@endif

            </div>
          </div>
		</div>
        <!-- /.row -->
		 <div class="row">          	  
			<div class="col-md-12">
            <div class="card">
              <div class="card-header p-2">
                <ul class="nav nav-pills">
                  <li class="nav-item"><a class="nav-link active" href="#activity" data-toggle="tab">Update Freight Invoice </a></li>
                  <li class="nav-item"><a class="nav-link" href="#timeline" data-toggle="tab">Attach Freight Documents</a></li>
				  <li class="nav-item"><a class="nav-link" href="{{ route('admin.nonftl.bulk-invoices.index') }}">Non-FTL Bulk Invoice Upload</a>
				  </li>
                </ul>
              </div><!-- /.card-header -->
              <div class="card-body">
                <div class="tab-content">
                  <div class="active tab-pane" id="activity">
                  
                    <form method="POST" action="{{ route('admin.freightdata.updateMultiple') }}">
                        @csrf
                    <div class="table-responsive-fixed border rounded shadow-sm bg-white consign-data-table table-container">
								<table class="table table-bordered border-dark table-hover" id="table"  style="table-layout:auto; width:auto;">
								  <thead>
									<tr>
									  <th style="background: #fce4d6; color: #0070c0;z-index:999;width:125px;" class="{{ count($entries)>0 ? 'sticky-col-1' : '' }}">S5 consignor short<br> name & location</th>
									  <th style="background: #fce4d6; color: #0070c0;z-index:999;width:125px;" class="{{ count($entries)>0 ? 'sticky-col-2' : '' }}">D5 consignor short<br> name & location</th>
									  <th style="background: #fce4d6; color: #0070c0;z-index:999;width:90px;" class="{{ count($entries)>0 ? 'sticky-col-3' : '' }}">Order Ref No.<br />( <small>Indent ID</small>)
										</th>
									  <th style="background: #fce4d6; color: #0070c0;z-index:999;width:80px;"class="{{ count($entries)>0 ? 'sticky-col-4' : '' }}">Charged<br /><small>Truck Type</small></th>
									  <th style="background: #fce4d6; color: #0070c0;z-index:999;width:60px;" class="{{ count($entries)>0 ? 'sticky-col-5' :'' }}">LR/CN No.</th>
									  <th style="background: #fce4d6; color: #0070c0;" class="">LR/CN Date</th>
									  <th style="background: #fce4d6; color: #0070c0;" class="">Freight PO</th>
									  <th style="background: #fce4d6; color: #0070c0;" class="">Freight GRN</th>
								 	<th style="background: #c6e0b4; color: #0070c0;" class="col-width">Freight <br>Invoice No.</th>
									<th style="background: #c6e0b4; color: #0070c0;" class="col-width">Invoice Dt.</th>
									<th style="background: #c6e0b4; color: #0070c0;">Amount<br>Excluding Tax</th>
									{{--<th style="background: #fce4d6; color: #0070c0;" class="col-width">Freight Invoice</th>
									<th style="background: #fce4d6; color: #0070c0;" class="col-width">POD</th>
									<th style="background: #fce4d6; color: #0070c0;" class="col-width">Approvals</th>						
									 <th style="background: #ddebf7; color: #0070c0;" class="col-width">Validate</th> 
									 <th style="background: #ddebf7; color: #0070c0;" class="col-width">Submit</th> 
									  <th style="background: #fce4d6; color: #0070c0;" class="col-width">Return</th>
									  <th style="background: #fce4d6; color: #0070c0;" class="col-width">Remark</th>
									   <th style="background: #fce4d6; color: #0070c0;" class="col-width">Custom </th>
									  <th style="background: #fce4d6; color: #0070c0;" class="col-width">Custom 1</th>
									  <th style="background: #fce4d6; color: #0070c0;" class="col-width">Custom 2</th>
									  <th style="background: #c6e0b4; color: #0070c0;" class="col-width">Custom 3</th>--}}
									  
									</tr>
								  </thead>
								  <tbody>
									@php
										$mismatchedIds = collect(session('mismatches', []))->pluck('id')->toArray();
                                        $invalidDateIds = collect(session('dateErrors', []))->pluck('id')->toArray();
										
									@endphp
									  @php($i=1)
									  @if(count($entries) > 0)
									  @foreach($entries as $billdata)
								  
									<tr class="{{ (in_array($billdata->id, $mismatchedIds) || in_array($billdata->id, $invalidDateIds)) ? 'table-danger mismatch-row' : '' }}" data-entry-id="{{ $billdata->id }}">
										<td class="sticky-col-1">{{$billdata->s5_consignor_short_name_and_location}}</td>
										<td class="sticky-col-2">{{$billdata->d5_consignor_short_name_and_location}}</td>
										<td class="sticky-col-3">{{$billdata->ref1}}</td>
										<td class="sticky-col-4">{{$billdata->truck_type}}</td>
										<td class="sticky-col-5">{{$billdata->lr_no}}</td>
										<td>{{$billdata->lr_cn_date}}</td>
										<td>{{$billdata->ref2}}</td>
										<td>{{$billdata->ref3}}</td>
									  
										<td>
											<input type="text" name="data[{{ $loop->index }}][freight_invoice_no]" value="{{ old('data.'.$loop->index.'.freight_invoice_no', $billdata->freight_invoice_no) }}">
										</td>
										<td>
											<input type="text" name="data[{{ $loop->index }}][freight_invoice_date]" value="{{ old('data.'.$loop->index.'.freight_invoice_date', $billdata->freight_invoice_date ? (preg_match('/^\d{4}-\d{2}-\d{2}/', (string) $billdata->freight_invoice_date) ? date('d/m/Y', strtotime($billdata->freight_invoice_date)) : $billdata->freight_invoice_date) : '') }}" placeholder="dd/mm/yyyy" maxlength="10">
										</td>
										<td>
											<input type="number" step="any" name="data[{{ $loop->index }}][freight_amount]" value="{{ old('data.'.$loop->index.'.freight_amount', $billdata->freight_amount) }}">
										</td>
											<input type="hidden" name="data[{{ $loop->index }}][id]" value="{{ $billdata->id }}">
											<input type="hidden" name="data[{{ $loop->index }}][lr_no]" value="{{ $billdata->lr_no }}">
											<input type="hidden" name="data[{{ $loop->index }}][freight_type]" value="{{ $billdata->freight_type }}">
									 
									 {{--  <td>{{$billdata->custom}}</td>
										  <td>{{$billdata->custom1}}</td>
										  <td>{{$billdata->custom2}}</td>
											<td>{{$billdata->custom3}}</td>
									 --}}
									 
										</tr>
									  
							  @endforeach
							  @else
								  <tr><td colspan="15">No data found</td></tr>
							  @endif
							  
						   </tbody>
						   
						   
					  </table>
					  
					
					 
					</div>
					<div class="row text-right">
						<div class="col-md-10">
						<button type="submit" class="btn btn-primary">Submit</button>
						</div>
					</div>
					</form>
                  </div>
                  <!-- /.tab-pane -->
                  <div class="tab-pane" id="timeline">
                    <!-- The timeline -->
                  	<div class="table-responsive-fixed border rounded shadow-sm bg-white consign-data-table">
						 
						<table id="billDataTable" class="table table-bordered border-dark table-hover">
							<thead>
							<tr>
								<th style="background: #fce4d6; color: #0070c0;z-index:999;width:120px;" class="sticky-col-1">S5 consignor short<br> name & location</th>
								<th style="background: #fce4d6; color: #0070c0;z-index:999;width:120px" class="sticky-col-2">D5 consignor short<br> name & location</th>
								<th style="background: #fce4d6; color: #0070c0;z-index:999;width:80px;" class="sticky-col-3">Order Ref No.<br />( <small>Indent ID</small>)
								</th>														  
								<th style="background: #fce4d6; color: #0070c0;z-index:999;width:30px;" class="sticky-col-4">LR/CN No.</th>								
								
								<th style="background: #fce4d6; color: #0070c0;z-index:999;width:40px;" class="sticky-col-5">Freight <br>Invoice No.</th>
								<th style="background: #fce4d6; color: #0070c0;">Invoice Dt.</th>
								<th style="background: #fce4d6; color: #0070c0;" class="">Amount<br>Excluding Tax</th>
								<th style="background: #fce4d6; color: #0070c0;" class="">Freight Invoice / POD / Approvals </th>
								{{-- <th style="background: #fce4d6; color: #0070c0;" class="">POD</th>
								<th style="background: #fce4d6; color: #0070c0;" class="">Approvals</th>						
								--}}
								
								<th style="background: #fce4d6; color: #0070c0;" class="">Validate</th> 
								<th style="background: #fce4d6; color: #0070c0;" class="">Submit</th> 
								<th style="background: #fce4d6; color: #0070c0;" class="">Return</th>
								<th style="background: #fce4d6; color: #0070c0;" class="">Remark</th>
								

							</tr>
						  </thead>
						<tbody>
							
						  @if(count($updatedentries) > 0)
						  @foreach($updatedentries as $updatedbilldata)
							  
						<tr>
							<td class="sticky-col-1">{{$updatedbilldata->s5_consignor_short_name_and_location}}</td>
							<td class="sticky-col-2">{{$updatedbilldata->d5_consignor_short_name_and_location}}</td>
							<td class="sticky-col-3">{{$updatedbilldata->ref1}}</td>
							<td class="sticky-col-4">{{$updatedbilldata->lr_no}}</td>			
							<td class="sticky-col-5">{{ $updatedbilldata->freight_invoice_no }}</td>
							<td>{{ $updatedbilldata->freight_invoice_date }}</td>
							<td>{{ number_format($updatedbilldata->freight_amount) }}</td>
							<td>
								<span class="uploaded-file" id="invoice-{{ $updatedbilldata->id }}">
									@if ($updatedbilldata->freight_invoice_file)
										<a href="{{ asset( $updatedbilldata->freight_invoice_file) }}" target="_blank"  class="btn btn-sm btn-primary">
											View
										</a>
										@if($updatedbilldata->submit!=1)
										<button class="btn btn-sm btn-danger delete-btn" data-id="{{ $updatedbilldata->id }}" data-filename="{{ $updatedbilldata->freight_invoice_file }}" data-type="invoice" data-target="invoice-{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}">Delete</button>
										@endif
									@else
										<input type="file" class="upload-input" data-id="{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}" data-type="invoice">
									@endif
								</span>
							</td>
							{{-- <td>								
								<span class="uploaded-file" id="pod-{{ $updatedbilldata->id }}">
									@if ($updatedbilldata->pod_file)
										<a href="{{ asset( $updatedbilldata->pod_file) }}" target="_blank" class="btn btn-sm btn-primary">
											View
										</a>
										@if($updatedbilldata->submit!=1)
										<button class="btn btn-sm btn-danger delete-btn" data-filename="{{ $updatedbilldata->pod_file }}" data-type="pod" data-target="pod-{{ $updatedbilldata->id }}" data-id="{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}">Delete</button>
										@endif
									@else
										<input type="file" class="upload-input" data-id="{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}" data-type="pod">
									@endif
								</span>
							</td>
							<td>
								@if ($updatedbilldata->freight_type=='ADHOC')
									<span class="uploaded-file" id="approval-{{ $updatedbilldata->id }}">
									@if ($updatedbilldata->approval_file)
										<a href="{{ asset($updatedbilldata->approval_file) }}" target="_blank">View</a>
										@if($updatedbilldata->submit!=1)
										<button class="btn btn-sm btn-danger delete-btn" data-filename="{{ $updatedbilldata->approval_file }}" data-id="{{ $updatedbilldata->id }}" data-type="approval" data-target="approval-{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}">Delete</button>
										@endif
									@else
										<input type="file" class="upload-input" data-id="{{ $updatedbilldata->id }}" data-lr="{{ $updatedbilldata->lr_no }}" data-type="approval">
									@endif
									</span>
									@else NA
								@endif
							</td>
							--}}
							<td>{!! ($updatedbilldata->validated_status=='submitted') 
									? '<span style="color: green;">&#9989;</span>' 
									: '<span style="color: red;">&#10060;</span>' 
								!!}</td>
							<td>{!! ($updatedbilldata->submit==1) 
									? '<span style="color: green;">&#9989;</span>' 
									: '<span style="color: red;">&#10060;</span>' 
								!!}</td>
							<td>{!! ($updatedbilldata->f_return==1) 
									? '<span style="color: green;">&#9989;</span>' 
									: '<span style="color: red;">&#10060;</span>' 
								!!}
								
								@if($updatedbilldata->f_return == 1)
								<button type="button" class="btn btn-sm btn-warning edit-returned-btn"
									data-id="{{ $updatedbilldata->id }}"
									data-invoice-no="{{ $updatedbilldata->freight_invoice_no }}"
									data-invoice-date="{{ $updatedbilldata->freight_invoice_date }}"
									data-amount="{{ $updatedbilldata->freight_amount }}"
									data-remark="{{ $updatedbilldata->validation_remark }}"
									data-invoice-file="{{ $updatedbilldata->freight_invoice_file ? asset($updatedbilldata->freight_invoice_file) : '' }}"
									data-pod-file="{{ $updatedbilldata->pod_file ? asset($updatedbilldata->pod_file) : '' }}"
									data-approval-file="{{ $updatedbilldata->approval_file ? asset($updatedbilldata->approval_file) : '' }}">
									Edit
								</button>
							@endif
								</td>
							<td>{{$updatedbilldata->validation_remark}}</td>
													 
						</tr>								  
						  @endforeach						 
						  @endif						  
					   </tbody>
					</table>
					</div>

				  </div>
                  <!-- /.tab-pane -->
					</div>
                <!-- /.tab-content -->
              </div><!-- /.card-body -->
            </div>
            <!-- /.nav-tabs-custom -->
          </div>
      
  </div><!-- /.container-fluid -->
</div>
</div>
<!-- /.content -->
<div class="modal fade" id="editReturnedModal" tabindex="-1">
    <div class="modal-dialog modal-lg">
        <form id="editReturnedForm" enctype="multipart/form-data">
            @csrf

            <input type="hidden" name="id" id="edit_id">

            <div class="modal-content">
                <div class="modal-header">
                    <h5 class="modal-title">Edit Returned Freight</h5>
                    <button type="button" class="close" data-dismiss="modal" aria-label="Close">
    <span aria-hidden="true">&times;</span>
</button>
                </div>

                <div class="modal-body">

                    <div class="row">
                        <div class="col-md-4">
                            <label>Freight Invoice No</label>
                            <input type="text" name="freight_invoice_no" id="edit_freight_invoice_no" class="form-control" required>
                        </div>

                        <div class="col-md-4">
                            <label>Freight Invoice Date</label>
                            <input type="date" name="freight_invoice_date" id="edit_freight_invoice_date" class="form-control" required>
                        </div>

                        <div class="col-md-4">
                            <label>Freight Amount</label>
                            <input type="number" step="0.01" name="freight_amount" id="edit_freight_amount" class="form-control" required>
                        </div>
                    </div>

                    <hr>

                    <div class="row">
                        <div class="col-md-4">
                            <label>Freight Invoice File(max 2 mb)</label>
							  <input type="file"
								   name="freight_invoice_file"
								   id="freight_invoice_file"
								   class="form-control"
								   accept=".pdf,.jpg,.jpeg,.png">
							<div id="invoice_file_link" class="mt-2"></div>
						
                        </div>

						{{--     <div class="col-md-4">
                            <label>POD File</label>
                            <input type="file"
								   name="pod_file"
								   id="pod_file"
								   class="form-control"
								   accept=".pdf,.jpg,.jpeg,.png">
							<div id="pod_file_link" class="mt-2"></div>
                        </div>--}}

                    </div>

                    <hr>

                    <label>Return Remark</label>
                    <textarea id="edit_return_remark" class="form-control" readonly></textarea>

                </div>

                <div class="modal-footer">
                    <button type="submit" class="btn btn-success">Update & Send for Validation</button>
                    <button type="button" class="btn btn-secondary" data-dismiss="modal">Close</button>
                </div>

            </div>
        </form>
    </div>
</div>
<script src="https://cdn.jsdelivr.net/npm/sweetalert2@11"></script>

<script>
document.addEventListener('DOMContentLoaded', function() {
    const table = document.getElementById('table');

    // Delegate paste event to table
    table.addEventListener('paste', function(e) {
        // Only handle paste when an input is focused
        if (document.activeElement.tagName !== 'INPUT') return;

        e.preventDefault();
        const clipboardData = e.clipboardData || window.clipboardData;
        const pastedData = clipboardData.getData('Text');

        // Split pasted data into rows and columns
        const rows = pastedData.split(/\r\n|\n|\r/).filter(row => row.length > 0);
        const startInput = document.activeElement;
        let startCell = startInput.closest('td');
        let startRow = startCell.parentElement;
        let rowIndex = Array.from(table.rows).indexOf(startRow);
        let colIndex = Array.from(startRow.cells).indexOf(startCell);

        // Loop through rows and columns and fill inputs
        rows.forEach((row, i) => {
            const cols = row.split('\t');
            const tr = table.rows[rowIndex + i];
            if (!tr) return;
            cols.forEach((col, j) => {
                const td = tr.cells[colIndex + j];
                if (!td) return;
                const input = td.querySelector('input');
                if (input) input.value = col;
            });
        });
    });
});
</script>

<script>
$(document).ready(function () {
    $(document).on('change', '.upload-input', function () {

        const fileInput = this;
        const file = fileInput.files[0];
        const lr_no = $(this).data('lr');
        const type = $(this).data('type');
        const id = $(this).data('id');

        if (!file) return;

        const formData = new FormData();
        formData.append('file', file);
        formData.append('lr_no', lr_no);
        formData.append('type', type);
        formData.append('id', id);
        formData.append('_token', '{{ csrf_token() }}');

        $.ajax({
            url: "{{ route('admin.file.upload') }}",
            type: "POST",
            data: formData,
            processData: false,
            contentType: false,

            success: function (response) {
                if (response.status === 'success') {
                    const fileId = `${type}-${id}`;
                    const fileBlock = `<a href="/uploads/${type}/${response.filename}" target="_blank" class="btn btn-sm btn-primary">View</a><button class="btn btn-sm btn-danger ml-2 delete-btn" data-filename="uploads/${type}/${response.filename}" data-id="${id}" data-type="${type}" data-target="${fileId}">Delete</button>`;
                    $(`#${fileId}`).html(fileBlock);
                }
            }
        });				
    });

});


</script>
<script>
$(document).ready(function () {

$(document).on('click', '.delete-btn', function () {
    const filename = $(this).data('filename');
    const type = $(this).data('type');
    const target = $(this).data('target');
    const id = $(this).data('id');
    const lr_no = target.split('-')[1]; // Assumes id format like 'invoice-123'

    if (!confirm("Are you sure you want to delete this file?")) {
        return;
    }

    $.ajax({
        url: '{{ route("admin.file.delete") }}',
        type: 'POST',
        data: {
            _token: '{{ csrf_token() }}',
            filename: filename,
            type: type,
            id: id
        },
        success: function (response) {
	            if (response.status === 'deleted') {
                const newInput = `
                    <input type="file" class="upload-input" data-lr="${lr_no}" data-type="${type}" data-id="${id}">
                `;
                $('#' + target).html(newInput);
            } else {
                alert('File not found.');
            }
        },
        error: function () {
            alert('Error while deleting file.');
        }
    });
});
});
</script>
@push('js')
<script>

$(document).ready(function () {

   
    $(document).on('click', '.edit-returned-btn', function () {

        $('#edit_id').val($(this).data('id'));

        $('#edit_freight_invoice_no').val($(this).data('invoice-no'));

        $('#edit_freight_invoice_date').val($(this).data('invoice-date'));

        $('#edit_freight_amount').val($(this).data('amount'));

        $('#edit_return_remark').val($(this).data('remark'));

      

        let invoiceFile = $(this).data('invoice-file');
        let podFile = $(this).data('pod-file');
        let approvalFile = $(this).data('approval-file');

        $('#invoice_file_link').html(
            invoiceFile
                ? '<a href="' + invoiceFile + '" target="_blank" class="btn btn-sm btn-primary">View Existing Invoice</a>'
                : '<span class="text-muted">No file</span>'
        );

        $('#pod_file_link').html(
            podFile
                ? '<a href="' + podFile + '" target="_blank" class="btn btn-sm btn-primary">View Existing POD</a>'
                : '<span class="text-muted">No file</span>'
        );

        $('#approval_file_link').html(
            approvalFile
                ? '<a href="' + approvalFile + '" target="_blank" class="btn btn-sm btn-primary">View Existing Approval</a>'
                : '<span class="text-muted">No file</span>'
        );

        $('#editReturnedModal').modal('show');
    });

    

    $(document).on('click', '.close-edit-modal', function () {

        $('#editReturnedModal').modal('hide');
    });


    $('#editReturnedForm').on('submit', function (e) {

        e.preventDefault();
		
		const maxSize = 2 * 1024 * 1024; // 2 MB

		let invoiceFile = $('#freight_invoice_file')[0];
		let podFile = $('#pod_file')[0]; // POD field is currently commented out

		if (
			invoiceFile.files.length > 0 &&
			invoiceFile.files[0].size > maxSize
		) {
			Swal.fire({
				icon: 'error',
				title: 'File Too Large',
				text: 'Invoice file size cannot exceed 2 MB.'
			});
			return false;
		}

		
        let formData = new FormData(this);

        Swal.fire({
            title: 'Updating...',
            text: 'Please wait',
            allowOutsideClick: false,
            didOpen: () => {
                Swal.showLoading();
            }
        });
		
		
		

        $.ajax({

            url: "{{ route('admin.freight.returned.ajax.update') }}",

            type: "POST",

            data: formData,

            processData: false,

            contentType: false,

            headers: {
                'X-CSRF-TOKEN': "{{ csrf_token() }}"
            },

            success: function (response) {

                $('#editReturnedModal').modal('hide');

                Swal.fire({
                    icon: 'success',
                    title: 'Success',
                    text: response.message
                }).then(() => {

                    location.reload();
                });
            },

            error: function (xhr) {

                let errorMsg = 'Something went wrong';

                if (xhr.responseJSON) {

                    if (xhr.responseJSON.message) {

                        errorMsg = xhr.responseJSON.message;
                    }

                    if (xhr.responseJSON.errors) {

                        errorMsg = '';

                        $.each(xhr.responseJSON.errors, function (key, value) {

                            errorMsg += value[0] + '<br>';
                        });
                    }
                }

                Swal.fire({
                    icon: 'error',
                    title: 'Error',
                    html: errorMsg
                });
            }
        });
    });

});

$('#freight_invoice_file').on('change', function () {

    const maxSize = 2 * 1024 * 1024;

    if (this.files.length && this.files[0].size > maxSize) {

        Swal.fire({
            icon: 'error',
            title: 'File Too Large',
            text: 'Freight Invoice File size cannot exceed 2 MB.'
        });

        $(this).val('');
    }
});

$('#pod_file').on('change', function () {

    const maxSize = 2 * 1024 * 1024;

    if (this.files.length && this.files[0].size > maxSize) {

        Swal.fire({
            icon: 'error',
            title: 'File Too Large',
            text: 'POD File size cannot exceed 2 MB.'
        });

        $(this).val('');
    }
});
</script>
@endpush
@endsection