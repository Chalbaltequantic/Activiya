
  <!-- Navbar -->
        <nav class="main-header navbar navbar-expand-md navbar-light navbar-white">
		<a href="/" class="navbar-brand">
        {{--<img src="../../dist/img/AdminLTELogo.png" alt="AdminLTE Logo" class="brand-image img-circle elevation-3"
		style="opacity: .8">--}}
        <span class="brand-text font-weight-light"><b>Activiya</b></span>
      </a>
	  <button class="navbar-toggler" type="button" data-toggle="collapse" data-target="#navbarCollapse" aria-controls="navbarCollapse" aria-expanded="false" aria-label="Toggle navigation">
		<span class="navbar-toggler-icon"></span>
	</button>
            <!-- Left navbar links -->
			<div class="collapse navbar-collapse" id="navbarCollapse">

            <ul class="navbar-nav">
              @if(Auth::user() && Auth::user()->role_id ==24)
					@if(Gate::allows('admin.users.index'))
						<li class="nav-item d-none d-sm-inline-block" style="z-index:1100;"><a href="{{ route('admin.users.index') }}" class="nav-link">Users</a></li>
						@endif
				@endif
				@if(Auth::user() && (Auth::user()->role_id == 1 || Auth::user()->role_id == 13))
					@if(Auth::user() && (Auth::user()->role_id == 1))
						<li class="nav-item d-none d-sm-inline-block">
							<a href="/admin/dashboard" class="nav-link">Home</a>
						</li>
					@endif
					
				<li class="nav-item dropdown">
					<a id="dropdownSubMenu1" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Masters</a>
					<ul aria-labelledby="dropdownSubMenu1" class="dropdown-menu border-0 shadow" style="z-index:1100;">
					    <!-- Level two dropdown-->
					@if(Gate::allows('admin.vendor'))	
					  <li class="dropdown-submenu dropdown-hover"  style="z-index:1100;">
						<a id="dropdownSubMenu2" href="#" role="button" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="dropdown-item dropdown-toggle">Vendor Master</a>
						<ul aria-labelledby="dropdownSubMenu2" class="dropdown-menu border-0 shadow" style="z-index:1100;">
						
						  <li style="z-index:1100;">
							<a tabindex="-1" href="{{ route('admin.vendor') }}" class="dropdown-item">View</a>
						  </li>
						
						  <li class="{{ request()->is('admin/vendor*') ? 'active' : '' }}"  style="z-index:1100;">
							<a tabindex="-1" href="{{ url('admin/vendor/addvendor') }}" class="dropdown-item">Add Vendor</a>
						  </li>

						</ul>
						</li>
					 @endif
					  <!-- End Level two -->
					  
					  @if(Gate::allows('admin.material'))	
					  <li class="dropdown-submenu dropdown-hover"  style="z-index:1100;">
						<a id="dropdownSubMenu3" href="#" role="button" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="dropdown-item dropdown-toggle">Material Master</a>
						<ul aria-labelledby="dropdownSubMenu3" class="dropdown-menu border-0 shadow" style="z-index:1100;">
						
						  <li style="z-index:1100;">
							<a tabindex="-1" href="{{ route('admin.materialdatalist') }}" class="dropdown-item">View</a>
						  </li>
						
						  <li class="{{ request()->is('admin/material*') ? 'active' : '' }}"  style="z-index:1100;">
							<a tabindex="-1" href="{{ route('admin.material') }}" class="dropdown-item">Upload Material Master</a>
						  </li>

						</ul>
						</li>
					 @endif
					  
					  @if(Gate::allows('admin.ratedata'))
						<li class="{{ request()->is('admin/ratedata*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.ratedata') }}" class="dropdown-item">Rate Master</a></li>
					 @endif
					 @if(Gate::allows('admin.ptlratedata'))
					 <li class="{{ request()->is('admin/ratedata*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.transport-rate-master.index') }}" class="dropdown-item">PTL Rate Master</a></li>
					 @endif
					 
					 @if(Gate::allows('admin.slab-master.index'))
					  <li class="{{ request()->is('admin/ratedata*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.slab-master.index') }}" class="dropdown-item">PTL Slab Master</a></li>
					  @endif
					  
					  @if(Gate::allows('admin.loadunloadmaster.index')) 
					  <li class="{{ request()->is('admin/ratedata*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.load-unload-master.index') }}" class="dropdown-item">Load Unload Master</a></li>
					 @endif
					 
					 @if(Gate::allows('admin.truck_master.index'))
						<li class="{{ request()->is('admin/ratedata*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.truck_master.index') }}" class="dropdown-item">Truck Master</a></li>
					@endif
					 @if(Gate::allows('admin.siteplantdata'))
						<li style="z-index:1100;"><a href="{{ route('admin.siteplantdata') }}" class="dropdown-item">Site Master</a></li>
					@endif
					@if(Gate::allows('admin.roles.index'))
						<li class=" {{ request()->is('admin/roles*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.roles.index') }}" class="dropdown-item">Roles</a></li>
					@endif
					@if(Gate::allows('admin.users.index'))
						<li class="{{ request()->is('admin/users*') ? 'active' : '' }}" style="z-index:1100;"><a href="{{ route('admin.users.index') }}" class="dropdown-item">Users</a></li>
					@endif
					@if(Gate::allows('admin.mapping'))
						<li class="{{ request()->is('admin/mapping*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ route('admin.mapping') }}" class="dropdown-item">Upload Vendor Mapping</a></li>
					@endif
					@if(Gate::allows('admin.mapping'))
						<li class="{{ request()->is('admin/mapping*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ route('admin.mappingdatalist') }}" class="dropdown-item">View Vendor Mapping</a></li>
					@endif
					
					@if(Gate::allows('admin.mapping'))
						<li class="{{ request()->is('admin/employeemapping*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ route('admin.employeemapping') }}" class="dropdown-item">Upload Employee Mapping</a></li>
					@endif
					@if(Gate::allows('admin.mapping'))
						<li class="{{ request()->is('admin/employeemapping*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ route('admin.employeemappingdatalist') }}" class="dropdown-item">View Employee Mapping</a></li>
					@endif
					
					
					
					@if(Gate::allows('admin.consignee-return-duration.data-list'))
						<li class="{{ request()->is('admin/consignee-return-duration*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ url('admin/consignee-return-duration/data-list') }}" class="dropdown-item">Consignee Return Duration</a></li>
					@endif
					@if(Gate::allows('admin.returnmanualupload'))
						<li class="{{ request()->is('admin/consignee-return-duration*') ? 'active' : '' }}"  style="z-index:1100;"><a href="{{ route('admin.returnmanualupload') }}" class="dropdown-item">Upload Consignee Return Duration</a></li>
					@endif
						<li class="dropdown-divider"></li>
				</ul>
				</li>
				@endif
				
					
				@if(Gate::allows('admin.billdatalist') || Gate::allows('admin.billdata') || Gate::allows('admin.freightdata') || Gate::allows('admin.validatefreightdata'))
				
				
				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu1" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Freight</a>
					<ul aria-labelledby="dropdownSubMenu1" class="dropdown-menu border-0 shadow">	
						@if(Gate::allows('admin.billdata'))
						<li class="{{ request()->is('admin/billdata*') ? 'active' : '' }}"><a href="{{ route('admin.billdata') }}" class="dropdown-item">Add New Freight Shipments</a></li>	
						@endif
						@if(Gate::allows('admin.billdatalist'))
						 <li class="{{ request()->is('admin/billdata/freight-shipment-history') ? 'active' : '' }}"><a href="{{ route('admin.billdatalist') }}" class="dropdown-item">Freight Shipment History</a></li>
						@endif	
						
						@if(Gate::allows('admin.freightdata'))
						  <li class="{{ request()->is('admin/freightdata*') ? 'active' : '' }}"><a href="{{ route('admin.freightdata') }}" class="dropdown-item">Freight Worksheet</a></li>
						@endif
						
						
						@if(Gate::allows('admin.validatefreightdata'))
						   <li class="{{ request()->is('admin/freightdata*') ? 'active' : '' }}"><a href="{{ route('admin.validatefreightdata') }}" class="dropdown-item">Validate Freight Bills</a></li>
						@endif						  
						  
						@if(Auth::user() && (Auth::user()->role_id == 1 ))
						   <li class="{{ request()->is('admin/freightdata*') ? 'active' : '' }}"><a href="{{ route('admin.freight-bill-processing.index') }}" class="dropdown-item">View Report</a></li>
						 @endif
						 
						 @if(Gate::allows('admin.invoice'))
							<li class="{{ request()->is('admin/freightdata*') ? 'active' : '' }}"><a href="{{ route('admin.invoice.list') }}" class="dropdown-item">Invoice</a></li>
						@endif
						@if(Auth::user() && (Auth::user()->role_id == 8 || Auth::user()->role_id == 4 || Auth::user()->role_id==1))
						<li class="{{ request()->routeIs('admin.freight.approve.reject*') ? 'active' : '' }}">
							<a href="{{ route('admin.freight.approve.reject') }}" class="dropdown-item">Freight Bill Approve / Reject
							</a>
						</li>
						@endif
						
						@if(Gate::allows('admin.vendorpolist.list'))
						<li class="{{ request()->routeIs('admin.vendor-pods.*') ? 'active' : '' }}">
							<a href="{{ route('admin.vendor-pods.index') }}" class="dropdown-item">
								{{--<i class="nav-icon fas fa-file-upload"></i>--}}
								<p>Vendor POD Upload</p>
							</a>
							
						</li>
						@endif
					</ul>
				</li>
				 @endif
				 
				 @if(Gate::allows('admin.appointmentdatalist') || Gate::allows('admin.appointment') || Gate::allows('admin.appointmentdatalist') || Gate::allows('admin.appointment_send_ho_consignee') || Gate::allows('admin.appointments.assign') || Gate::allows('admin.appointments.accept') || Gate::allows('admin.appointmentdata') || Gate::allows('admin.appointments.deliverystatus') || Gate::allows('admin.appointments.podfile'))
				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu2" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Appointment</a>
					<ul aria-labelledby="dropdownSubMenu2" class="dropdown-menu border-0 shadow">	
					@if(Gate::allows('admin.appointment'))
					 <li class=""><a href="{{ route('admin.appointment') }}" class="dropdown-item">Add/Upload Shipments</a></li>
					@endif
					 @if(Gate::allows('admin.appointmentdatalist'))
					 <li class=""><a href="{{ route('admin.appointmentdatalist') }}" class="dropdown-item">Shipments History</a></li>
					@endif
					@if(Gate::allows('admin.appointment_send_ho_consignee'))
					<li class=""><a href="{{ route('admin.appointment_send_ho_consignee') }}" class="dropdown-item">Branch/Site – Appointment Request Board</a></li>
					@endif
					@if(Gate::allows('admin.appointments.assign'))
					<li class=""><a href="{{ route('admin.appointments.assign') }}" class="dropdown-item">Central – Appointment Request Board</a></li>@endif					
					@if(Gate::allows('admin.appointments.accept'))
					<li class=""><a href="{{ route('admin.appointments.accept') }}" class="dropdown-item">Appointment Acceptance</a></li> 
					@endif
					@if(Gate::allows('admin.appointmentdata'))
					<li class=""><a href="{{ route('admin.appointmentdata') }}" class="dropdown-item">Update Truck & Driver Details</a></li>
					@endif
					
					{{-- @if(Auth::user() && (Auth::user()->role_id == 12 || Auth::user()->role_id == 14 || Auth::user()->role_id==1)) --}}
					
					@if(Gate::allows('admin.appointments.deliverystatus'))
					<li class=""><a href="{{ route('admin.appointments.deliverystatus') }}" class="dropdown-item">Delivery Stage/Status</a></li>
					@endif
					
					@if(Gate::allows('admin.appointments.podfile'))
					  <li class=""><a href="{{ route('admin.appointments.podfile') }}" class="dropdown-item">Upload POD</a></li>
					 @endif 
					</ul>
				</li>
				
				@endif	
					@if(Gate::allows('admin.spotbylist') || Gate::allows('admin.spotby') || Gate::allows('admin.selectvendor') || Gate::allows('admin.vendor.quotes.index')|| Gate::allows('admin.buyerB1R2Quote') || Gate::allows('admin.vendor.quotes.round2') || Gate::allows('admin.buyerB1R3Quote') || Gate::allows('admin.buyerQuoteRound3Approver') )
					 <li class="nav-item dropdown">
						<a id="dropdownSubMenu2" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Quotation</a>
						<ul aria-labelledby="dropdownSubMenu2" class="dropdown-menu border-0 shadow">
								@if(Gate::allows('admin.spotby'))					
									 <li class=""><a href="{{ route('admin.spotby') }}" class="dropdown-item">Add/Upload RFQ</a></li>					 
								@endif
								@if(Gate::allows('admin.spotbylist'))	
									<li class=""><a href="{{ route('admin.spotbylist') }}" class="dropdown-item">RFQ History</a></li>
								@endif	
								@if(Gate::allows('admin.selectvendor'))
									<li class=""><a href="{{ route('admin.selectvendor') }}" class="dropdown-item">Buyer Round 1</a></li>
								@endif
								@if(Gate::allows('admin.vendor.quotes.index'))
									<li class=""><a href="{{ route('admin.vendor.quotes.index') }}" class="dropdown-item">Supplier Round 1</a></li>
								@endif
								@if(Gate::allows('admin.buyerB1R2Quote'))
									<li class=""><a href="{{ route('admin.buyerB1R2Quote') }}" class="dropdown-item">Buyer Round 2</a></li>
								@endif	
								@if(Gate::allows('admin.vendor.quotes.round2'))
									<li class=""><a href="{{ route('admin.vendor.quotes.round2') }}" class="dropdown-item">Supplier Round 2</a></li>
								@endif	
								@if(Gate::allows('admin.buyerB1R3Quote'))
									<li class=""><a href="{{ route('admin.buyerB1R3Quote') }}" class="dropdown-item">Buyer Round 3</a></li>
								@endif	
								@if(Gate::allows('admin.buyerQuoteRound3Approver'))
									<li class=""><a href="{{ route('admin.buyerQuoteRound3Approver') }}" class="dropdown-item">Approver</a></li>
								@endif	
									
							</ul>
						</li>
					@endif
			
				
				@if(Gate::allows('admin.trackingdatalist') || Gate::allows('admin.trackingdata') || Gate::allows('admin.vendortrackingdataupdate') || Gate::allows('admin.update_by_vendor_consign'))
				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu2" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">In Tracking</a>
					<ul aria-labelledby="dropdownSubMenu2" class="dropdown-menu border-0 shadow">
					@if(Gate::allows('admin.trackingdata'))	
					 <li class=""><a href="{{ route('admin.trackingdata') }}" class="dropdown-item">Add/Upload Tracking</a></li>					 
					@endif
					@if(Gate::allows('admin.trackingdatalist'))	
					<li class=""><a href="{{ route('admin.trackingdatalist') }}" class="dropdown-item">Tracking History</a></li>
					@endif
					@if(Gate::allows('admin.vendortrackingdataupdate'))
					<li class=""><a href="{{ route('admin.vendortrackingdataupdate') }}" class="dropdown-item">Tracking Update by Vendor</a></li>
					@endif
					@if(Gate::allows('admin.update_by_vendor_consign'))
					<li class=""><a href="{{ route('admin.update_by_vendor_consign') }}" class="dropdown-item">Tracking Update by Consignor/Consignee/Vendor</a></li>
					@endif
					</ul>
				</li>
				@endif


				@if(Gate::allows('admin.lot') || Gate::allows('admin.allocation') || Gate::allows('admin.autoindentallocation') || Gate::allows('admin.approve_llocation') || Gate::allows('admin.V_Indent') || Gate::allows('admin.approve_indent') || Gate::allows('admin.V_Placement_Status') || Gate::allows('admin.Track_Placement_Status') || Gate::allows('admin.Manual_Indent'))	

				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu4" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">LOT</a>
					<ul aria-labelledby="dropdownSubMenu4" class="dropdown-menu border-0 shadow">
					@if(Gate::allows('admin.allocation'))
					 <li class=""><a href="{{ route('admin.lop') }}" class="dropdown-item">Allocation</a></li>
					@endif
					<li class=""><a href="{{route('admin.qualifiedloadsummary')}}" class="dropdown-item">Indent</a></li>
										
					@if(Gate::allows('admin.autoindentallocation'))
					 <li class=""><a href="{{ route('admin.loadsummary_auto_allocation') }}" class="dropdown-item">Auto Indent Allocation</a></li>	
					@endif
					@if(Gate::allows('admin.approve_llocation'))
					  <li class=""><a href="{{route('admin.loadSummaryApproval')}}" class="dropdown-item">Approve Allocation</a></li>	
					@endif
					@if(Gate::allows('admin.V_Indent'))
						<li class=""><a href="{{ route('admin.vendor.loads') }}" class="dropdown-item"> V_Indent</a></li>
					@endif
					@if(Gate::allows('admin.approve_indent'))	
						<li class=""><a href="{{ route('admin.loadsummary.allocation.send') }}" class="dropdown-item">Approve Indent</a></li>
					@endif
					@if(Gate::allows('admin.V_Placement_Status'))	
						<li class=""><a href="{{ route('admin.update.placement.status') }}" class="dropdown-item">V_Placement Status</a></li>	
					@endif
					@if(Gate::allows('admin.lr'))	
					<li class=""><a href="{{ route('admin.lr.list') }}" class="dropdown-item">LR Copy</a></li>
					@endif
					
					@if(Gate::allows('admin.Track_Placement_Status'))
						<li class=""><a href="{{ route('admin.track.placement.status') }}" class="dropdown-item">Track Placement Status</a></li>
					@endif
					@if(Gate::allows('admin.Manual_Indent'))
						<li class=""><a href="{{ route('admin.manualloadSummarydatalist') }}" class="dropdown-item">Manual Indent</a></li>
					@endif	
					
					
					</ul>
				</li>
				@endif
				
				 @if(Gate::allows('admin.preappointment.adduploadd.shipments') || Gate::allows('admin.pre.appointment.shipment.history') || Gate::allows('admin.pre.appointment.request.board') || Gate::allows('admin.update.preappointment.status') || Gate::allows('admin.preappointment.delivery.stage.status') || Gate::allows('admin.pre.appointment.upload.pod') ||  				 
				 Gate::allows('admin.upload.po') ||
				 Gate::allows('admin.upload.po.datalist') ||
				 Gate::allows('admin.upload.grn') ||
				 Gate::allows('admin.grn.list') ||
				 Gate::allows('admin.poVSgrn.list')				 
				 )
				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu2" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Pre Appointment</a>
					<ul aria-labelledby="dropdownSubMenu2" class="dropdown-menu border-0 shadow">
					@if(Gate::allows('admin.upload.po'))
					<li class=""><a href="{{ route('admin.smart-po.upload') }}" class="dropdown-item">Upload PO</a></li>
					@endif
					@if(Gate::allows('admin.upload.po.datalist'))
					<li class=""><a href="{{ route('admin.smart-po.index') }}" class="dropdown-item">PO Data List</a></li>
					@endif
					@if(Gate::allows('admin.preappointment.adduploadd.shipments'))
					 <li class=""><a href="{{ route('admin.preappointment') }}" class="dropdown-item">Add/Upload Shipments</a></li>
					@endif
					@if(Gate::allows('admin.pre.appointment.shipment.history'))
					 <li class=""><a href="{{ route('admin.preappointmentdatalist') }}" class="dropdown-item">Shipments History</a></li>
					@endif
					
					@if(Gate::allows('admin.pre.appointment.request.board'))
					<li class=""><a href="{{ route('admin.pre_appointment_request_boards') }}" class="dropdown-item">Appointment Request Board</a></li>
					@endif				
					
					@if(Gate::allows('admin.update.preappointment.status'))
					<li class=""><a href="{{ route('admin.appointmentlr.detail.data.update') }}" class="dropdown-item">Update Appointment Status</a></li>
					@endif
					
					
					@if(Gate::allows('admin.preappointment.delivery.stage.status'))
					<li class=""><a href="{{ route('admin.preappointments.deliverystatus') }}" class="dropdown-item">Delivery Stage/Status</a></li>
					@endif
					
					@if(Gate::allows('admin.pre.appointment.upload.pod'))
					  <li class=""><a href="{{ route('admin.preappointments.podfile') }}" class="dropdown-item">Upload POD</a></li>
					@endif 
					@if(Gate::allows('admin.upload.grn'))
					<li class=""><a href="{{ route('admin.smart-grn.upload') }}" class="dropdown-item">Upload GRN</a></li>
					@endif
					@if(Gate::allows('admin.grn.list'))
					<li class=""><a href="{{ route('admin.smart-grn.index') }}" class="dropdown-item">GRN Data List</a></li>
					@endif	
					@if(Gate::allows('admin.poVSgrn.list'))
					<li class=""><a href="{{ route('admin.smart-grn.reconciliation.index') }}" class="dropdown-item">PO vs GRN</a></li>
					@endif
					</ul>
				</li>
				@endif
				
				{{-- @if(Auth::user() &&  Auth::user()->role_id==1) --}}
					@if(Gate::allows('admin.digiwim.bin-master.index') || Gate::allows('admin.digiwim.addupload') 
					|| Gate::allows('admin.digiwim.unloading') 
					|| Gate::allows('admin.digiwim.createunloading') 
					|| Gate::allows('admin.digiwim.addupload.preloading') 
					|| Gate::allows('admin.digiwim.preloading.datalist')
					|| Gate::allows('admin.digiwim.preloading.list')
					|| Gate::allows('admin.digiwim.ledger')
					|| Gate::allows('admin.digiwim.Inventory')
					|| Gate::allows('admin.digiwim.egr')
					|| Gate::allows('admin.digiwim.egp') 
					|| Gate::allows('admin.digiwim.ira')
					|| Gate::allows('admin.digiwim.mgoods.po.uploads')
					) 
				 <li class="nav-item dropdown">
					<a id="dropdownSubMenu21" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Digi Wim</a>
					<ul aria-labelledby="dropdownSubMenu21" class="dropdown-menu border-0 shadow">	
					
					@if(Gate::allows('admin.digiwim.addupload'))
					 <li class=""><a href="{{ route('admin.digiWim') }}" class="dropdown-item">Add/Upload Digi Wim</a></li>
					@endif
					@if(Gate::allows('admin.digiwim.bin-master.index'))
					 <li class=""><a href="{{ route('admin.digiwimdatalist') }}" class="dropdown-item">Data List</a></li>
					@endif 
					@if(Gate::allows('admin.digiwim.uploading'))
					 <li class=""><a href="{{ route('admin.digiwim.operation.list') }}" class="dropdown-item">Unloading List</a>
					 </li>
					 @endif
					 
					 @if(Gate::allows('admin.digiwim.createuploading'))
					 <li class=""><a href="{{ route('admin.digiwim.operation.create') }}" class="dropdown-item">Create Unloading</a>
					 </li>
					 @endif
					 
					 @if(Gate::allows('admin.digiwim.addupload.preloading'))
					 <li class=""><a href="{{ route('admin.digiWimPreloading') }}" class="dropdown-item">Add/Upload Digi Wim Preloading</a></li>
					@endif
					
					@if(Gate::allows('admin.digiwim.preloading.datalist'))
					 <li class=""><a href="{{ route('admin.digiwimpreloadingdatalist') }}" class="dropdown-item">Preloading Data List</a></li>
					@endif
					@if(Gate::allows('admin.digiwim.preloading.list'))
					 <li class=""><a href="{{ route('admin.digiwimpreloading.operation.list') }}" class="dropdown-item">Preloading List</a>
					 </li>
					@endif 
					@if(Gate::allows('admin.digiwim.addupload.preloading'))
					 <li class=""><a href="{{ route('admin.digiwimpreloading.operation.create') }}" class="dropdown-item">Create Preloading</a>
					 </li>
					@endif 
					@if(Gate::allows('admin.digiwim.ledger')) 
					 <li class=""><a href="{{ route('admin.digiwim.ledger') }}" class="dropdown-item">Ledger</a>
					 </li>
					@endif
					@if(Gate::allows('admin.digiwim.Inventory'))	
					  <li class=""><a href="{{ route('admin.digiwim.inventory') }}" class="dropdown-item">Inventory</a>
					 </li>
					@endif
					@if(Gate::allows('admin.digiwim.egr'))	
					  <li class=""><a href="{{ route('admin.digiwim-egr.index') }}" class="dropdown-item">EGR </a>
					 </li>
					@endif

					@if(Gate::allows('admin.digiwim.egp'))	
					 <li class=""><a href="{{ route('admin.digiwim-egp.index') }}" class="dropdown-item">EGP </a>
					 </li>
					@endif
					@if(Gate::allows('admin.digiwim.mgoods.po.uploads'))	
					  <li class=""><a href="{{route('admin.digiwim-goods-po.index')}}" class="dropdown-item">M Goods Po Upload </a>
					 </li>
					@endif 
					@if(Gate::allows('admin.digiwim.ira'))
					 <li class=""><a href="{{route('admin.digiwim-inventory-ira.index')}}" class="dropdown-item">IRA</a>
					 </li>
					@endif						 
						
						
					</ul>
				</li>
				@endif
				
				@if(Gate::allows('admin.giconsignee.upload') || Gate::allows('admin.tvendor') || Gate::allows('admin.insurance.claim')) 	
					<li class="nav-item dropdown">
						<a id="dropdownSubMenu22" href="#" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" class="nav-link dropdown-toggle">Insurance</a>
						<ul aria-labelledby="dropdownSubMenu22" class="dropdown-menu border-0 shadow">	
						@if(Gate::allows('admin.giconsignee.upload')) 
							<li class=""><a href="{{ route('admin.insurance.index') }}" class="dropdown-item">GI Consignee Upload</a></li>
						@endif
						@if(Gate::allows('admin.tvendor')) 
							<li class=""><a href="{{ route('admin.insurance.t-vendor') }}" class="dropdown-item">T Vendor</a></li>
						@endif
						@if(Gate::allows('admin.insurance.claim'))
							<li class=""><a href="{{ route('admin.insurance.claim-bills') }}" class="dropdown-item">Insurance Claim</a></li>	
						@endif
						 </ul>
					</li>	 
				@endif
				
				@if(Auth::check() && !empty(Auth::user()->vendor_code))
				<li class="nav-item dropdown" id="spotbuyNotificationDropdown">

					<a class="nav-link dropdown-toggle" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false" href="#"
					   title="Spot Buy Notifications">
						<i class="far fa-bell"></i>
						<span class="badge badge-warning navbar-badge" id="spotbuyNotificationCount" style="display:none;">0</span>

					</a>


					<div class="dropdown-menu dropdown-menu-lg dropdown-menu-right">
						<span class="dropdown-item dropdown-header">
							<span id="spotbuyNotificationHeaderCount">0</span>
							Spot Buy Notifications
						</span>
						<div class="dropdown-divider"></div>

						<div id="spotbuyNotificationList">
							<div class="dropdown-item text-center text-muted">
								<i class="fas fa-spinner fa-spin mr-2"></i>
								Loading notifications...
							</div>
						</div>
						<div class="dropdown-divider"></div>
						<a href="{{ route('admin.spotbuy.notifications.index') }}" class="dropdown-item dropdown-footer">View All Notifications</a>

					</div>

				</li>
				@endif
				
				<li class="nav-item dropdown user-menu">
					<a href="#" class="nav-link dropdown-toggle" data-toggle="dropdown" aria-haspopup="true" aria-expanded="false">
						<span class="d-none d-md-inline">Welcome {{ auth()->user()->name }}</span>
					</a>
					<ul class="dropdown-menu dropdown-menu-lg dropdown-menu-right">

						<!-- Menu Footer -->
						<li class="user-footer">

							<!-- Change Password -->
							<a href="{{ route('admin.change.password') }}" class="btn btn-default btn-flat">
								<i class="fas fa-key"></i> Change Password
							</a>

							<!-- Logout -->
							<a href="{{ route('logout') }}" class="btn btn-default btn-flat float-right"
							   onclick="event.preventDefault(); document.getElementById('logout-form').submit();">
								<i class="fas fa-sign-out-alt"></i> Logout
							</a>
							<form id="logout-form" action="{{ route('logout') }}" method="POST" class="d-none">
							@csrf
							</form>

						</li>
					</ul>
				</li>
				
            </ul>

            <!-- Right navbar links -->
           
        
			</div>
		</nav>
        <!-- /.navbar -->