<?php

namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use Illuminate\Http\Request;


use PhpOffice\PhpSpreadsheet\IOFactory;
use Illuminate\Support\Facades\DB;

//use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Carbon;
use Illuminate\Support\Str;
use Illuminate\Support\Facades\Gate;
use Illuminate\Support\Facades\File;
use Illuminate\Support\Facades\Log;
use Illuminate\Support\Facades\Mail;

use App\Models\Billdata;
use App\Models\Vendor;
use App\Models\Ratedata;
use App\Models\TruckMaster;
use App\Models\Siteplant;
use App\Models\Admin;
use App\Models\Tracking;
use App\Models\FreightBillApprovalHistory;
use App\Models\FreightValidationHistory;

use App\Jobs\SendValidatedFreightMailJob;
use Auth;


class BilldataController extends Controller
{
    //
	public function __construct()
    {
        $this->middleware('auth:admin');     
    }
	
	public function index(Request $request)
    {
        $title = 'Bill Data Upload';
        $pagetitle = $title.' Listing';
             
        return view('admin.billdata.index',compact(['pagetitle','title']));
    }
	
	/*public function billdatalist(Request $request)
    {
        $title = 'Bill Data Upload';
        $pagetitle = $title.' Listing';
       $user_role = Auth::user()->role_id;
		$data = $request->all();        
	    $billdatalist = Billdata::orderBy('created_at', 'desc')->get();       
        return view('admin.billdata.billdatalist',compact(['pagetitle','title','billdatalist','user_role']));
    }*/
	
	public function billdatalist(Request $request)
	{
		$title = 'Bill Data Upload';
		$pagetitle = $title.' Listing';
		$user_role = Auth::user()->role_id;
		$data = $request->all();

		$perPage = $request->get('per_page',25);

		if(!in_array($perPage,[10,25,50,100]))
		{
			$perPage = 25;
		}

		$sortBy = $request->get('sort_by','created_at');
		$sortDirection = $request->get('sort_direction','desc');

		$allowedSortColumns = [
			's5_consignor_short_name_and_location',
			'd5_consignor_short_name_and_location',
			'vendor_name',
			'truck_type',
			'consignor_name',
			'consignor_code',
			'consignor_location',
			'consignee_name',
			'consignee_code',
			'consignee_location',
			'ref1',
			'vendor_code',
			't_code',
			'lr_no',
			'lr_cn_date',
			'a_amount',
			'ref2',
			'ref3',
			'freight_type',
			'ap_status',
			'created_at',
			'returned_at',
			'freight_info_updated_at',
			'freight_invoice_no',
			'freight_invoice_date',
			'status'
		];

		if(!in_array($sortBy,$allowedSortColumns))
		{
			$sortBy = 'created_at';
		}

		if(!in_array($sortDirection,['asc','desc']))
		{
			$sortDirection = 'desc';
		}

		$query = Billdata::query();

		if($request->filled('search'))
		{
			$search = trim($request->search);

			$query->where(function($q) use ($search)
			{
				$q->where('s5_consignor_short_name_and_location','like','%'.$search.'%')
				->orWhere('d5_consignor_short_name_and_location','like','%'.$search.'%')
				->orWhere('vendor_name','like','%'.$search.'%')
				->orWhere('vendor_code','like','%'.$search.'%')
				->orWhere('truck_type','like','%'.$search.'%')
				->orWhere('consignor_name','like','%'.$search.'%')
				->orWhere('consignor_code','like','%'.$search.'%')
				->orWhere('consignor_location','like','%'.$search.'%')
				->orWhere('consignee_name','like','%'.$search.'%')
				->orWhere('consignee_code','like','%'.$search.'%')
				->orWhere('consignee_location','like','%'.$search.'%')
				->orWhere('ref1','like','%'.$search.'%')
				->orWhere('ref2','like','%'.$search.'%')
				->orWhere('ref3','like','%'.$search.'%')
				->orWhere('t_code','like','%'.$search.'%')
				->orWhere('lr_no','like','%'.$search.'%')
				->orWhere('freight_type','like','%'.$search.'%')
				->orWhere('ap_status','like','%'.$search.'%')
				->orWhere('freight_invoice_no','like','%'.$search.'%');
			});
		}

		$billdatalist = $query
			->orderBy($sortBy,$sortDirection)
			->paginate($perPage);

		$billdatalist->appends($request->query());

		if($request->ajax())
		{
			return view(
				'admin.billdata.billdatalist_ajax',
				compact(
					'billdatalist',
					'user_role',
					'sortBy',
					'sortDirection'
				)
			)->render();
		}

		return view(
			'admin.billdata.billdatalist',
			compact(
				'pagetitle',
				'title',
				'billdatalist',
				'user_role',
				'perPage',
				'sortBy',
				'sortDirection'
			)
		);
	}
	
	public function exportBilldata(Request $request)
	{
		
		$sortBy = $request->get('sort_by','created_at');
		$sortDirection = $request->get('sort_direction','desc');

		$allowedSortColumns = [
			's5_consignor_short_name_and_location',
			'd5_consignor_short_name_and_location',
			'vendor_name',
			'truck_type',
			'consignor_name',
			'consignor_code',
			'consignor_location',
			'consignee_name',
			'consignee_code',
			'consignee_location',
			'ref1',
			'vendor_code',
			't_code',
			'lr_no',
			'lr_cn_date',
			'a_amount',
			'ref2',
			'ref3',
			'freight_type',
			'ap_status',
			'created_at',
			'returned_at',
			'freight_info_updated_at',
			'freight_invoice_no',
			'freight_invoice_date',
			'status'
		];

		if(!in_array($sortBy,$allowedSortColumns))
		{
			$sortBy = 'created_at';
		}

		if(!in_array($sortDirection,['asc','desc']))
		{
			$sortDirection = 'desc';
		}

		$query = Billdata::query();

		if($request->filled('search'))
		{
			$search = trim($request->search);

			$query->where(function($q) use ($search)
			{
				$q->where('s5_consignor_short_name_and_location','like','%'.$search.'%')
				->orWhere('d5_consignor_short_name_and_location','like','%'.$search.'%')
				->orWhere('vendor_name','like','%'.$search.'%')
				->orWhere('vendor_code','like','%'.$search.'%')
				->orWhere('truck_type','like','%'.$search.'%')
				->orWhere('consignor_name','like','%'.$search.'%')
				->orWhere('consignor_code','like','%'.$search.'%')
				->orWhere('consignor_location','like','%'.$search.'%')
				->orWhere('consignee_name','like','%'.$search.'%')
				->orWhere('consignee_code','like','%'.$search.'%')
				->orWhere('consignee_location','like','%'.$search.'%')
				->orWhere('ref1','like','%'.$search.'%')
				->orWhere('ref2','like','%'.$search.'%')
				->orWhere('ref3','like','%'.$search.'%')
				->orWhere('t_code','like','%'.$search.'%')
				->orWhere('lr_no','like','%'.$search.'%')
				->orWhere('freight_type','like','%'.$search.'%')
				->orWhere('ap_status','like','%'.$search.'%')
				->orWhere('freight_invoice_no','like','%'.$search.'%');
			});
		}

		$billdata = $query->orderBy($sortBy,$sortDirection)->get();

		$spreadsheet = new \PhpOffice\PhpSpreadsheet\Spreadsheet();

		$sheet = $spreadsheet->getActiveSheet();

		$sheet->setTitle('Bill Data');

		$headings = [
			'S5 Consignor Short Name & Location',
			'D5 Consignor Short Name & Location',
			'Vendor Name',
			'Truck Type',
			'Consignor Name',
			'Consignor Code',
			'Consignor Location',
			'Consignee Name',
			'Consignee Code',
			'Consignee Location',
			'Ref1',
			'Vendor Code',
			'T Code',
			'LR/CN No.',
			'LR CN Date',
			'A Amount',
			'Freight PO',
			'Freight GRN',
			'Freight Type',
			'AP Status',
			'Created Date',
			'Return At',
			'Submitted At',
			'Invoice No.',
			'Invoice Date',
			'Status'
		];


		foreach($headings as $columnIndex => $heading)
		{
			$sheet->setCellValue(
				[$columnIndex + 1,1],
				$heading
			);
		}

		$rowNumber = 2;
		foreach($billdata as $row)
		{
			$sheet->setCellValue([1,$rowNumber],$row->s5_consignor_short_name_and_location);
			$sheet->setCellValue([2,$rowNumber],$row->d5_consignor_short_name_and_location);
			$sheet->setCellValue([3,$rowNumber],$row->vendor_name);
			$sheet->setCellValue([4,$rowNumber],$row->truck_type);
			$sheet->setCellValue([5,$rowNumber],$row->consignor_name);

			$sheet->setCellValueExplicit(
				[6,$rowNumber],
				(string)$row->consignor_code,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValue([7,$rowNumber],$row->consignor_location);
			$sheet->setCellValue([8,$rowNumber],$row->consignee_name);

			$sheet->setCellValueExplicit(
				[9,$rowNumber],
				(string)$row->consignee_code,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValue([10,$rowNumber],$row->consignee_location);

			$sheet->setCellValueExplicit(
				[11,$rowNumber],
				(string)$row->ref1,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValueExplicit(
				[12,$rowNumber],
				(string)$row->vendor_code,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValueExplicit(
				[13,$rowNumber],
				(string)$row->t_code,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValueExplicit(
				[14,$rowNumber],
				(string)$row->lr_no,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValue([15,$rowNumber],$row->lr_cn_date);
			$sheet->setCellValue([16,$rowNumber],$row->a_amount);

			$sheet->setCellValueExplicit(
				[17,$rowNumber],
				(string)$row->ref2,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValueExplicit(
				[18,$rowNumber],
				(string)$row->ref3,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValue([19,$rowNumber],$row->freight_type);
			$sheet->setCellValue([20,$rowNumber],$row->ap_status);
			$sheet->setCellValue([21,$rowNumber],$row->created_at);
			$sheet->setCellValue([22,$rowNumber],$row->returned_at);
			$sheet->setCellValue([23,$rowNumber],$row->freight_info_updated_at);

			$sheet->setCellValueExplicit(
				[24,$rowNumber],
				(string)$row->freight_invoice_no,
				\PhpOffice\PhpSpreadsheet\Cell\DataType::TYPE_STRING
			);

			$sheet->setCellValue([25,$rowNumber],$row->freight_invoice_date);

			$sheet->setCellValue(
				[26,$rowNumber],
				$row->status == 1 ? 'Active' : 'Inactive'
			);

			$rowNumber++;
		}

		$sheet->getStyle('A1:Z1')
			->getFont()
			->setBold(true);

		$sheet->freezePane('A2');

		$sheet->setAutoFilter('A1:Z1');

		foreach(range('A','Z') as $column)
		{
			$sheet->getColumnDimension($column)->setAutoSize(true);
		}

		$fileName =	'bill-data-'.date('Y-m-d-H-i-s').'.xlsx';


		$writer =	new \PhpOffice\PhpSpreadsheet\Writer\Xlsx($spreadsheet);


		return response()->streamDownload(
			function() use ($writer)
			{
				$writer->save('php://output');
			},
			$fileName,
			[
				'Content-Type' =>
				'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
			]
		);
	}
	
	
	
	public function import(Request $request)
    {
        $request->validate([
            'excel_file' => 'required|file|mimes:xls,xlsx'
        ]);

        $file = $request->file('excel_file');
        $spreadsheet = IOFactory::load($file->getPathname());
        $sheet = $spreadsheet->getActiveSheet();
        $rows = $sheet->toArray(null, true, true, true);
		
		$created_by = Auth::user()->id; 
		
		$createddate = date('Y-m-d');

		$errorRows = [];
		$insertedCount = 0;
		$validData = [];

        DB::beginTransaction();
        try {
            foreach ($rows as $index => $row) {
                if ($index == 1) continue; // skip header row
				
				 $rowNumber = $index + 1;
				if (count(array_filter($row, fn($value) => trim((string)$value) !== '')) === 0) {
						continue;
					}
				$lr_cn_date = $row['M'];

				$lr_cndate = Carbon::parse($lr_cn_date)->format('Y-m-d');
				
				$a_amount = preg_replace("/,+/", "", $row['N']);
				
				$s5_consignor_short_name_location = Siteplant::where("plant_site_code", $row['B'])->first(["s5_d5_short_name"]);

				$d5_consignee_short_name_location = Siteplant::where("plant_site_code", $row['E'])->first(["s5_d5_short_name"]);
				
				/*
				custom field  will be used for mode 
				Custom1(no of cases)	Custom2(driver_number)	Custom3(truck_no)
				
				to get tracking data while uploading bill data
				*/
                $data = [
                    'consignor_name' => $row['A'] ?? null,
                    'consignor_code' => $row['B'] ?? null,
                    'consignor_location' => $row['C'] ?? null,
                    's5_consignor_short_name_and_location' => $s5_consignor_short_name_location->s5_d5_short_name ?? null,
                    'consignee_name' => $row['D'] ?? null,
                    'consignee_code' => $row['E'] ?? null,
                    'consignee_location' => $row['F'] ?? null,
                    'd5_consignor_short_name_and_location' => $d5_consignee_short_name_location->s5_d5_short_name ?? null,
                    'ref1' => $row['G'] ?? null,
                    'vendor_code' => $row['H'] ?? null,
                    'vendor_name' => $row['I'] ?? null,
                    't_code' => $row['J'] ?? null,
                    'truck_type' => $row['K'] ?? null,
                    'lr_no' => $row['L'] ?? null,
                    'lr_cn_date' => isset($row['M']) ? $lr_cndate : null,
                    'a_amount' => $a_amount ?? null,
                    'ref2' => $row['O'] ?? null,
                    'ref3' => $row['P'] ?? null,
                    'freight_type' => $row['Q'] ?? null,
                    'ap_status' => $row['R'] ?? null,
                    'custom' => $row['S'] ?? null,
                    'custom1' => $row['T'] ?? null,
                    'custom2' => $row['U'] ?? null,
                    'custom3' => $row['V'] ?? null,
                    'created_at' => $createddate,
                    'created_by' => Auth::user()->id,
                    'status' => '1'
                ];
                   // 'delivery_due_date' => $delivery_due_date,                   

				$data_tracking = [
				'indent_no' => $data['ref1'],
				'customer_po_no' => $data['ref2'],
				'origin' => $data['consignor_location'],
				'destination' => $data['consignee_location'] ,
				'vendor_name' => $data['vendor_name'],
				'vendor_code' => $data['vendor_code'],				
				'vehicle_type' => $data['truck_type'],
				'lr_no' => $data['lr_no'],								
				'cases' => $data['custom1'],
				'driver_number' => $data['custom2'],
				'truck_no' => $data['custom3'],				
				'dispatch_date' => $data['lr_cn_date'],
				'created_at' => $createddate,
				'created_by' => Auth::user()->id,
				'status' => '1'
			];
			
			/////get TAT and distance from site plant using consignor location, consignee location and mode(custom field) 
			
			$rate_master_tat_distance = Ratedata::select('tat', 'distance')
			->where('consignee_location', $data['consignee_location'])
			->where('consignor_location', $data['consignor_location'])
			->where('mode', $data['custom'])
			->first();
				
			$tat = $rate_master_tat_distance->tat ?? null;
			$distance = $rate_master_tat_distance->distance ?? null;
			
			$data_tracking['lead_time'] = $tat;
			$data_tracking['distance'] = $distance;
			
			$dispatchdate = Carbon::parse($data['lr_cn_date'])->format('Y-m-d');
				
			$data_tracking['delivery_due_date'] = date('Y-m-d', strtotime($dispatchdate . ' +' . $tat . ' days'));
			
		 
		 // Check vendor code
            $vendorExists = Vendor::where('vendor_code', $data['vendor_code'])->exists();
            if (!$vendorExists) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Vendor code not found'];
                continue;
            }

            // Check truck code
            $truckExists = TruckMaster::where('code', $data['t_code'])->exists();
            if (!$truckExists) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Truck code not found'];
                continue;
            }

            // Check consignor code
            $consignorExists = Siteplant::where('plant_site_code', $data['consignor_code'])->exists();
            if (!$consignorExists) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Consignor code not found'];
                continue;
            }

            // Check consignee code
            $consigneeExists = Siteplant::where('plant_site_code', $data['consignee_code'])->exists();
            if (!$consigneeExists) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Consignee code not found'];
                continue;
            }

            // Check rate master
			
			$today = date('Y-m-d');
			
			if(empty($data['custom']))
			{
				$errorRows[] = ['row' => $rowNumber, 'reason' => 'Mode can not be empty'];
                continue;
			}
			
            $rateRecord = Ratedata::where('consignor_code', $data['consignor_code'])
                ->where('consignee_code', $data['consignee_code'])
                ->where('vendor_code', $data['vendor_code'])
                ->where('t_code', $data['t_code'])
				->where('mode', $data['custom'])
				 ->whereDate('validity_start', '<=', $data['lr_cn_date'])
				->whereDate('validity_end', '>=', $data['lr_cn_date'])
                ->first();

            if (!$rateRecord) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Rate master record not found'];
                continue;
            }

            // Check amount match
            if (floatval($rateRecord->a_amount) != floatval($data['a_amount'])) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Amount does not match rate master'];
                continue;
            }

            // ---- DUPLICATE CHECK ----
           /* $exists = Billdata::where('ref1', $data['ref1'])
                ->where('ref3', $data['ref3'])
                ->where('lr_no', $data['lr_no'])
                ->exists();

            if ($exists) {
                $errorRows[] = ['row' => $rowNumber, 'reason' => 'Duplicate bill entry'];
                continue;
            }*/
			
			  // Check for duplicate using ref1, ref3, lr_no
            $cleanRef1 = !empty($data['ref1']) ? (int)$data['ref1'] : null;
			$cleanRef3 = !empty($data['ref3']) ? (int)$data['ref3'] : null;
			
			if ($cleanRef1 !== null) {
				$existsref1 = Billdata::where('ref1', $cleanRef1)->exists();
				if ($existsref1) {
					$errorRows[] = [
						'row' => $rowNumber,
						'reason' => 'Duplicate Ref1 entry: ' . $cleanRef1
					];
					continue;
				}
			}

				if ($cleanRef3 !== null) {
					$existsref3 = Billdata::where('ref3', $cleanRef3)->exists();
					if ($existsref3) {
						$errorRows[] = [
							'row' => $rowNumber,
							'reason' => 'Duplicate Ref3 entry: ' . $cleanRef3
						];
						continue;
					}
				}
				
				$cleanLrNo = trim((string)($data['lr_no'] ?? ''));
				if ($cleanLrNo !== '') {
					$existslrno = Billdata::where('lr_no', $cleanLrNo)->exists();
					if ($existslrno) {
						$errorRows[] = [
							'row' => $rowNumber,
							'reason' => 'Duplicate LR NO entry: ' . $cleanLrNo
						];
						continue;
					}
				}

            // ---- INSERT ----
            $bill = Billdata::create($data);
			$insertedCount++;
			
				if ($bill) {
					 Tracking::create($data_tracking);
				}
			
            }

            DB::commit();
			
			 if ($insertedCount === 0) {
            // No data inserted
            return back()
                ->with([
                    'errorRows' => $errorRows,
                    'error' => 'Please correct the highlighted errors.',
                ]);
        }

        // Success, maybe partial insert
        return redirect()->back()->with([
            'success' => "$insertedCount rows inserted successfully.",
            'failedRows' => $errorRows
        ]);
			
			
           // return redirect()->back()->with('success', 'Excel imported successfully!');
        } catch (\Exception $e) {
            DB::rollback();
            return redirect()->back()->with('error', 'Error: ' . $e->getMessage());
        }
    }
	
	public function getBilldataDetails($id)
	{
		$billdata = Billdata::find($id);
		$userid = auth()->user()->id; //get loggedin user id		
		return view('admin.billdata.editbilldata', compact('billdata'));
	}

	public function save_billdata(Request $request)
	{
		$validatedData = $request->validate(
			[
				'consignor_name' => 'required',
				'consignor_code' => 'required',
				'status' => 'required',
			],
			[
				'consignor_name.required' => 'Please enter title',
				'consignor_code.required' => 'Please enter title',
				'status.required' => 'Please Select status',
			]
		);
			$id = $request->id;
			
			$s5_consignor_short_name_location = Siteplant::where("plant_site_code", $request->consignor_code)->first(["s5_d5_short_name"]);

			$d5_consignee_short_name_location = Siteplant::where("plant_site_code", $request->consignee_code)->first(["s5_d5_short_name"]);
			
			Billdata::find($id)->update([
				'consignor_name' => $request->consignor_name,
				'consignor_code' => $request->consignor_code,
				'consignor_location' => $request->consignor_location,
				's5_consignor_short_name_and_location' => $s5_consignor_short_name_location->s5_d5_short_name,
				'consignee_name' => $request->consignee_name,
				'consignee_code' => $request->consignee_code,
				'consignee_location' => $request->consignee_location,
				'd5_consignor_short_name_and_location' => $d5_consignee_short_name_location->s5_d5_short_name,
				't_code' => $request->t_code,
				'truck_type' => $request->truck_type,
				'lr_no' => $request->lr_no,
				'lr_cn_date' => $request->lr_cn_date,
				'a_amount' => $request->a_amount,
				'ref2' => $request->ref2,
				'ref3' => $request->ref3,
				'freight_type' => $request->freight_type,
				'ap_status' => $request->ap_status,
				'custom' => $request->custom,
				'updated_at' => Carbon::now(),
				'status' => $request->status,
			]);
			return Redirect('/admin/freight-shipment-history')->with('success', 'Data updated successfully!');
		
	}
	
	
	public function DeleteBillData($id)
	{
		$billdata = Billdata::find($id);		
		Billdata::find($id)->delete();
		return Redirect('/admin/freight-shipment-history')->with('success', 'Data deleted successfully!');
	}
	
	
	//manual Upload
	
	public function manualupload()
	{
		$userid = auth()->user()->id; //get loggedin user id		
		return view('admin.billdata.manualupload');
	}

	public function save_manual_billdata(Request $request)
	{
		
		$created_by = Auth::user()->id; 
		
		$createddate = date('Y-m-d');
		$consignor_name     = $request->input('consignor_name', []);
		
		//print_r($consignor_name); exit;
		$consignor_code     = $request->input('consignor_code', []);
		$consignor_location = $request->input('consignor_location', []);
		$s5_consignor_short_name_and_location = $request->input('s5_consignor_short_name_and_location', []);
		$consignee_name = $request->input('consignee_name', []);
		$consignee_code = $request->input('consignee_code', []);
		$consignee_location = $request->input('consignee_location', []);
		$d5_consignor_short_name_and_location = $request->input('d5_consignor_short_name_and_location', []);
		$ref1 = $request->input('ref1', []);
		$vendor_code = $request->input('vendor_code', []);
		$vendor_name = $request->input('vendor_name', []);
		$t_code = $request->input('t_code', []);
		$truck_type = $request->input('truck_type', []);
		$lr_no = $request->input('lr_no', []);
		$lr_cn_date = $request->input('lr_cn_date', []);
		$amount = $request->input('a_amount', []);
		$ref2 = $request->input('ref2', []);
		$ref3 = $request->input('ref3', []);
		$freight_type = $request->input('freight_type', []);
		$ap_status = $request->input('ap_status', []);
		$custom = $request->input('custom', []);
		$cases = $request->input('custom1', []);
		$driver_number = $request->input('custom2', []);
		$truck_no = $request->input('custom3', []);
			

		$count = count($consignor_name);
		
		$errorRows = [];
		$insertedCount = 0;
		$validData = [];

        DB::beginTransaction();
        try {
            for ($i = 0; $i < $count; $i++) {

                $rowNumber = $i + 1;
				$lrcndate = $lr_cn_date[$i];

				$lr_cndate = Carbon::parse($lrcndate)->format('Y-m-d');
				
				$a_amount = preg_replace("/,+/", "", $amount[$i]);
				if(!empty($consignor_name[$i]) && !empty($consignee_name[$i]) && !empty($consignee_code[$i]) && !empty($lr_no))
				{
					$s5_consignor_short_name_location = Siteplant::where("plant_site_code", $consignor_code[$i])->first(["s5_d5_short_name"]);

					$d5_consignee_short_name_location = Siteplant::where("plant_site_code", $consignee_code[$i])->first(["s5_d5_short_name"]);
					
					
					$data = [
						'consignor_name' => $consignor_name[$i] ?? null,
						'consignor_code' => $consignor_code[$i] ?? null,
						'consignor_location' => $consignor_location[$i] ?? null,
						's5_consignor_short_name_and_location' => $s5_consignor_short_name_location->s5_d5_short_name ?? null,
						'consignee_name' => $consignee_name[$i] ?? null,
						'consignee_code' => $consignee_code[$i] ?? null,
						'consignee_location' => $consignee_location[$i] ?? null,
						'd5_consignor_short_name_and_location' => $d5_consignee_short_name_location->s5_d5_short_name ?? null,
						'ref1' => $ref1[$i] ?? null,
						'vendor_code' => $vendor_code[$i] ?? null,
						'vendor_name' => $vendor_name[$i] ?? null,
						't_code' => $t_code[$i] ?? null,
						'truck_type' => $truck_type[$i] ?? null,
						'lr_no' => $lr_no[$i] ?? null,
						'lr_cn_date' =>  $lr_cndate ?? null,
						'a_amount' => $a_amount ?? null,
						'ref2' => $ref2[$i] ?? null,
						'ref3' => $ref3[$i] ?? null,
						'freight_type' => $freight_type[$i] ?? null,
						'ap_status' => $ap_status[$i] ?? null,
						'custom' => $custom[$i] ?? null,
						'custom1' => $cases[$i] ?? null,
						'custom2' => $driver_number[$i] ?? null,
						'custom3' => $custom[$i] ?? null,
						'created_at' => $createddate,
						'created_by' => Auth::user()->id,
						'status' => '1'
					];
					
					$data_tracking = [
						'indent_no' => $data['ref1'],
						'customer_po_no' => $data['ref2'],
						'origin' => $data['consignor_location'],
						'destination' => $data['consignee_location'] ,
						'vendor_name' => $data['vendor_name'],
						'vendor_code' => $data['vendor_code'],				
						'vehicle_type' => $data['truck_type'],
						'lr_no' => $data['lr_no'],								
						'cases' => $data['custom1'],
						'driver_number' => $data['custom2'],
						'truck_no' => $data['custom3'],				
						'dispatch_date' => $data['lr_cn_date'],
						'created_at' => $createddate,
						'created_by' => Auth::user()->id,
						'status' => '1'
					];
			
			/////get TAT and distance from site plant using consignor location, consignee location and mode(custom field) 
			
			$rate_master_tat_distance = Ratedata::select('tat', 'distance')
			->where('consignee_location', $data['consignee_location'])
			->where('consignor_location', $data['consignor_location'])
			->where('mode', $data['custom'])
			->first();
				
			$tat = $rate_master_tat_distance->tat ?? null;
			$distance = $rate_master_tat_distance->distance ?? null;
			
			$data_tracking['lead_time'] = $tat;
			$data_tracking['distance'] = $distance;
			
			$dispatchdate = Carbon::parse($data['lr_cn_date'])->format('Y-m-d');
				
			$data_tracking['delivery_due_date'] = date('Y-m-d', strtotime($dispatchdate . ' +' . $tat . ' days'));
			
					//check Mode
					if(empty($data['custom']))
					{
						$errorRows[] = ['row' => $rowNumber, 'reason' => 'Mode can not be empty'];
						continue;
					}
						// Check vendor code
					if(!empty($data['vendor_code']))
					{
						$vendorExists = Vendor::where('vendor_code', $data['vendor_code'])->exists();
						if (!$vendorExists) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Vendor code not found'];
							continue;
						}
					}

					// Check truck code
					if(!empty($data['t_code']))
					{
						$truckExists = TruckMaster::where('code', $data['t_code'])->exists();
						if (!$truckExists) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Truck code not found'];
							continue;
						}
					}

					// Check consignor code
					if(!empty($data['consignor_code']))
					{
						$consignorExists = Siteplant::where('plant_site_code', $data['consignor_code'])->exists();
						if (!$consignorExists) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Consignor code not found'];
							continue;
						}
					}

					// Check consignee code
					if(!empty($data['consignee_code']))
					{	
						$consigneeExists = Siteplant::where('plant_site_code', $data['consignee_code'])->exists();
						if (!$consigneeExists) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Consignee code not found'];
							continue;
						}
					}

					// Check rate master
					if(!empty($data['consignor_code']))
					{
						//$today = date('Y-m-d');
						$rateRecord = Ratedata::where('consignor_code', $data['consignor_code'])
							->where('consignee_code', $data['consignee_code'])
							->where('vendor_code', $data['vendor_code'])
							->where('t_code', $data['t_code'])
							->where('mode', $data['custom'])
							->whereDate('validity_start', '<=', $lr_cndate)
							->whereDate('validity_end', '>=', $lr_cndate)
							->first();

						if (!$rateRecord) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Rate master record not found'];
							continue;
						}
					}

					// Check amount match
					if(!empty($data['a_amount']))
					{	
						if (floatval($rateRecord->a_amount) != floatval($data['a_amount'])) {
							$errorRows[] = ['row' => $rowNumber, 'reason' => 'Amount does not match rate master'];
							continue;
						}
					}
                // Check for duplicate using ref1, ref3, lr_no
				
				$cleanRef1 = !empty($data['ref1']) ? (int)$data['ref1'] : null;
				$cleanRef3 = !empty($data['ref3']) ? (int)$data['ref3'] : null;
				
				
				
                if ($cleanRef1 !== null) {
					$existsref1 = Billdata::where('ref1', $cleanRef1)->exists();
					if ($existsref1) {
						$errorRows[] = [
							'row' => $rowNumber,
							'reason' => 'Duplicate Ref1 entry: ' . $cleanRef1
						];
						continue;
					}
				}

				if ($cleanRef3 !== null) {
					$existsref3 = Billdata::where('ref3', $cleanRef3)->exists();
					if ($existsref3) {
						$errorRows[] = [
							'row' => $rowNumber,
							'reason' => 'Duplicate Ref3 entry: ' . $cleanRef3
						];
						continue;
					}
				}
				
				$cleanLrNo = trim((string)($data['lr_no'] ?? ''));
				if ($cleanLrNo !== '') {
					$existslrno = Billdata::where('lr_no', $cleanLrNo)->exists();
					if ($existslrno) {
						$errorRows[] = [
							'row' => $rowNumber,
							'reason' => 'Duplicate LR NO entry: ' . $cleanLrNo
						];
						continue;
					}
				}
					
				
					// ---- INSERT ----
				$bill = Billdata::create($data);
					$insertedCount++;
					if($bill) 
					{
						Tracking::create($data_tracking);
					}
				}
            }
			//print_r($errorRows); exit;
            DB::commit();
			
			if ($insertedCount === 0) {
            // No data inserted
            return back()
                ->withInput()
                ->with([
                    'errorRows' => $errorRows,
                    'error' => 'No data inserted. Please correct the highlighted errors.',
                ]);
				
				
        }

        // Success, maybe partial insert
        return redirect()->back()->with([
            'success' => "$insertedCount rows inserted successfully.",
            'failedRows' => $errorRows
        ]);
		
			
        } catch (\Exception $e) {
            DB::rollback();
           //return redirect()->back()->withInput()->with('error', 'Error: ' . $e->getMessage());
			return redirect()->back()->withInput()->with('error', 'Error: Something went wrong.');
        }
		
	}
	
	/// Freight details update
	public function bill_data_freight_index()
    { 
        $title = 'Bill Data freight details Upload';
        $pagetitle = $title.' Listing';
		$created_by = Auth::user()->role_id;
		
       if (Auth::user()->role_id =='5' || Auth::user()->role_id =='20')  ////Account1
	   { 
        // Filter records for account1
		
			$usr_id = Auth::user()->id;
			$vendorCode = Auth::user()->vendor_code;
			$entries = Billdata::select([
				'id', 's5_consignor_short_name_and_location', 'd5_consignor_short_name_and_location', 
				'ref1', 'truck_type', 'lr_no', 'lr_cn_date',
				'ref2', 'ref3', 'a_amount', 'vendor_code'
			])
			->whereNull('freight_invoice_no')
			->whereNull('freight_invoice_date')
			->whereNull('freight_amount')
			->where('vendor_code', $vendorCode)
			//->whereDate('created_at', Carbon::today())
			->get();
			
			$updatedentries = Billdata::select([
				'id', 's5_consignor_short_name_and_location', 'd5_consignor_short_name_and_location', 
				'ref1', 'truck_type', 'lr_no', 'lr_cn_date',
				'ref2', 'ref3', 'freight_invoice_no', 'freight_invoice_date', 'freight_amount',
				'freight_invoice_file', 'pod_file', 'approval_file', 'validated_status','submit', 'f_return', 'validation_remark','vendor_code'
			])
			->where('freight_invoice_no','<>','')
			->whereNotNull('freight_invoice_date')
			->where('freight_amount', '<>','')
			->where('vendor_code', $vendorCode)
			->get();
		} 
		else 
		{        
			$entries = Billdata::select([
				'id', 's5_consignor_short_name_and_location', 'd5_consignor_short_name_and_location', 
				'ref1', 'truck_type', 'lr_no', 'lr_cn_date',
				'ref2', 'ref3', 'a_amount', 'vendor_code'
			])
			->whereNull('freight_invoice_no')
			->whereNull('freight_invoice_date')
			->whereNull('freight_amount')
			->get();
			
			$updatedentries = Billdata::select([
				'id', 's5_consignor_short_name_and_location', 'd5_consignor_short_name_and_location', 
				'ref1', 'truck_type', 'lr_no', 'lr_cn_date',
				'ref2', 'ref3', 'freight_invoice_no', 'freight_invoice_date', 'freight_amount',
				'freight_invoice_file', 'pod_file', 'approval_file', 'validated_status','submit', 'f_return', 'validation_remark','vendor_code'
			])
			->where('freight_invoice_no','<>','')
			->whereNotNull('freight_invoice_date')
			->where('freight_amount', '<>','')
			->get();
		}  
		
        return view('admin.billdata.freightupdate',compact(['pagetitle','title','entries','updatedentries']));
    }
	
	/*public function updateMultiple(Request $request)
	{
		$amountMismatches = [];
        $fileErrors = [];
        $saveErrors = [];
		$successCount = 0;


		foreach ($request->data as $row) 
		{
			$entry = Billdata::find($row['id']);
			if (!$entry) {
                continue; // skip if entry not found
            }

			// Normalize entered amount (remove commas)
			//$enteredAmount = (int)str_replace(',', '', $row['amount']);
			$enteredAmount = (int)preg_replace("/,+/", "", $row['freight_amount']);
			$expectedAmount = (int)$entry->a_amount; 
			
			$freight_inv_dt = $row['freight_invoice_date'];
			//$freightinv_date = Carbon::parse($freight_inv_dt)->format('Y-m-d');

			$date = Carbon::createFromFormat('!d/m/Y', $freight_inv_dt);
			$freightinv_date = $date->format('Y-m-d');
			
			$lr_no = $entry->lr_no;
			
			 if ($enteredAmount !== $expectedAmount) {
                $amountMismatches[] = [
                    'id' => $entry->id,
                    'order_ref_no' => $entry->ref1 ?? 'N/A',
                    'entered' => $row['freight_amount'],
                    'expected' => number_format($expectedAmount)
                ];
                continue;
            }
			
			
			$createddate = date('Y-m-d');
			 try{
					$entry->freight_invoice_no = $row['freight_invoice_no'];
					$entry->freight_invoice_date = $freightinv_date;
					$entry->freight_amount = $enteredAmount;
					$entry->freight_info_updated_by = Auth::user()->id;				
					$entry->freight_info_updated_at = $createddate;				
					$entry->save();
					 $successCount++;
				} 
				catch (\Exception $e) 
				{

					Log::error("Save failed for LR No: {$lr_no} — Error: " . $e->getMessage());
					
					$saveErrors[] = "Unexpected error while saving data for LR No: {$lr_no}";
				}
		} //for loop 
		
		 // Prepare messages
			$successMessage = null;

			if ($successCount > 0) {
				$successMessage = "{$successCount} record(s) updated successfully.";
			}

			if ($successCount === 0 && empty($amountMismatches) && empty($saveErrors)) {
				$successMessage = "No changes were made.";
			}
		 return redirect()->back()->with([
        'success' => $successMessage,
            'mismatches' => $amountMismatches,
            'fileErrors' => $fileErrors,
            'saveErrors' => $saveErrors,
			]);
	}*/
	
	
	public function updateMultiple(Request $request)
	{
		$amountMismatches = [];
		$fileErrors = [];
		$saveErrors = [];
		$dateErrors = [];
		$successCount = 0;

		foreach ($request->data as $row)
		{
			$entry = Billdata::find($row['id']);
			if (!$entry) {
				continue; // skip if entry not found
			}
			// Check whether all three freight invoice fields are entered
			$freightInvoiceNo = trim($row['freight_invoice_no'] ?? '');
			$freight_inv_dt = trim($row['freight_invoice_date'] ?? '');
			$freightAmount = trim($row['freight_amount'] ?? '');

			// Skip the row if any of the three fields is blank
			if ($freightInvoiceNo === '' || $freight_inv_dt === '' || $freightAmount === '')
			{
				continue;
			}
			
			// Normalize entered amount (remove commas)
			//$enteredAmount = (int)str_replace(',', '', $row['amount']);
			$enteredAmount = (int)preg_replace("/,+/", "", $row['freight_amount']);
			$expectedAmount = (int)$entry->a_amount;

			$lr_no = $entry->lr_no;
			
			    // Check duplicate freight invoice number
			$existingInvoice = Billdata::where('freight_invoice_no', $freightInvoiceNo)
				->where('id', '!=', $entry->id)
				->first();

			if ($existingInvoice) {
				$invoiceErrors[] = [
					'id' => $entry->id,
					'order_ref_no' => $entry->ref1 ?? 'N/A',
					'lr_no' => $lr_no,
					'invoice_no' => $freightInvoiceNo,
					'existing_lr_no' => $existingInvoice->lr_no,
					'message' => "Invoice number {$freightInvoiceNo} already exists in the database."
				];
				continue;
			}

			// Validate Freight Invoice Date (dd/mm/yyyy)

			$dateValidator = \Illuminate\Support\Facades\Validator::make(
				['freight_invoice_date' => $freight_inv_dt],
				['freight_invoice_date' => 'required|date_format:d/m/Y']
			);

			if ($dateValidator->fails()) {
				$dateErrors[] = [
					'id' => $entry->id,
					'order_ref_no' => $entry->ref1 ?? 'N/A',
					'lr_no' => $lr_no,
					'entered' => $freight_inv_dt,
					'expected' => 'dd/mm/yyyy (e.g. 17/10/2026)'
				];
				continue;
			}

			// Convert valid date to MySQL format
			$date = Carbon::createFromFormat('!d/m/Y', $freight_inv_dt);
			$freightinv_date = $date->format('Y-m-d');

			if ($enteredAmount !== $expectedAmount) {
				$amountMismatches[] = [
					'id' => $entry->id,
					'order_ref_no' => $entry->ref1 ?? 'N/A',
					'entered' => $row['freight_amount'],
					'expected' => $expectedAmount
				];
				continue;
			}

			$createddate = date('Y-m-d');

			try {
				$entry->freight_invoice_no = $row['freight_invoice_no'];
				$entry->freight_invoice_date = $freightinv_date;
				$entry->freight_amount = $enteredAmount;
				$entry->freight_info_updated_by = Auth::user()->id;
				$entry->freight_info_updated_at = $createddate;
				$entry->save();
				$successCount++;
			}
			catch (\Exception $e)
			{
				Log::error("Save failed for LR No: {$lr_no} — Error: " . $e->getMessage());

				$saveErrors[] = "Unexpected error while saving data for LR No: {$lr_no}";
			}
		} //for loop

		// Prepare messages
		$successMessage = null;

		if ($successCount > 0) {
			$successMessage = "{$successCount} record(s) updated successfully.";
		}

		if ($successCount === 0 && empty($amountMismatches) && empty($saveErrors) && empty($dateErrors)) {
			$successMessage = "No changes were made.";
		}

		return redirect()->back()->withInput()->with([
			'success' => $successMessage,
			'mismatches' => $amountMismatches,
			'fileErrors' => $fileErrors,
			'saveErrors' => $saveErrors,
			'dateErrors' => $dateErrors,
		]);
	}

	
	///////////////////Freight data information validate 
	
	public function freight_info_validate_index()
	{
		$title = 'Bill Data freight details Validate';
		$pagetitle = $title.' Listing';
		$created_by = Auth::user()->role_id;

		/* Pending validation */
		$entries = Billdata::from('bill_data_upload as b')
			->leftJoin('rate_master as rm', function ($join) {
				$join->on('rm.id', '=', DB::raw("
					(
						SELECT rm2.id
						FROM rate_master rm2
						WHERE rm2.consignor_code = b.consignor_code
						  AND rm2.consignee_code = b.consignee_code
						  AND rm2.vendor_code = b.vendor_code
						  AND rm2.t_code = b.t_code
						  AND DATE(rm2.validity_start) <= DATE(b.lr_cn_date)
						  AND DATE(rm2.validity_end) >= DATE(b.lr_cn_date)
						ORDER BY rm2.validity_start DESC, rm2.id DESC
						LIMIT 1
					)
				"));
			})
			->select([
				'b.*',
				'rm.custom5 as rate_custom5',
			])
			->whereNotNull('b.freight_invoice_no')
			->where('b.freight_invoice_no', '!=', '')
			->where(function ($q) {
				$q->whereNull('b.submit')
				  ->orWhere('b.submit', 0);
			})
			->where(function ($q) {
				$q->whereNull('b.f_return')
				  ->orWhere('b.f_return', 0);
			})
			->orderBy('b.vendor_name', 'asc')
			->orderBy('b.created_at', 'desc')
			->get();


		/* Already submitted / returned entries*/
		$updatedentries = Billdata::from('bill_data_upload as b')
			->leftJoin('rate_master as rm', function ($join) {
				$join->on('rm.id', '=', DB::raw("
					(
						SELECT rm2.id
						FROM rate_master rm2
						WHERE rm2.consignor_code = b.consignor_code
						  AND rm2.consignee_code = b.consignee_code
						  AND rm2.vendor_code = b.vendor_code
						  AND rm2.t_code = b.t_code
						  AND DATE(rm2.validity_start) <= DATE(b.lr_cn_date)
						  AND DATE(rm2.validity_end) >= DATE(b.lr_cn_date)
						ORDER BY rm2.validity_start DESC, rm2.id DESC
						LIMIT 1
					)
				"));
			})
			->select([
				'b.id',
				'b.s5_consignor_short_name_and_location',
				'b.d5_consignor_short_name_and_location',
				'b.ref1',
				'b.truck_type',
				'b.lr_no',
				'b.lr_cn_date',
				'b.ref2',
				'b.freight_invoice_no',
				'b.freight_invoice_date',
				'b.freight_amount',
				'b.freight_invoice_file',
				'b.pod_file',
				'b.approval_file',
				'b.validated_status',
				'b.submit',
				'b.f_return',
				'b.validation_remark',
				'b.vendor_name',
				'rm.custom5 as rate_custom5',
			])
			->whereNotNull('b.freight_invoice_no')
			->where('b.freight_invoice_no', '!=', '')
			->whereNotNull('b.freight_invoice_date')
			->whereNotNull('b.freight_amount')
			->where(function ($q) {
				$q->where('b.submit', 1)
				  ->orWhere('b.f_return', 1);
			})
			->orderBy('b.vendor_name', 'asc')
			->orderBy('b.created_at', 'desc')
			->get();

		return view(
			'admin.billdata.freight_detail_validate',
			compact('pagetitle', 'title', 'entries', 'updatedentries')
		);
	}
	

	
	public function validateAjax(Request $request)
	{
		$results = [];

		foreach ($request->input('rows', []) as $row) {

			if (empty($row['id'])) {
				continue;
			}

			$entry = Billdata::find($row['id']);

			if (!$entry) {
				continue;
			}

			$valid = true;

			// Existing amount validation
			if (
				(float) preg_replace('/[^0-9.]/', '', $entry->a_amount) !==
				(float) preg_replace('/[^0-9.]/', '', $entry['freight_amount'])
			) {
				$valid = false;
			}

			// Existing Invoice/POD check remains disabled
			if (
				empty($entry->freight_invoice_file) ||
				empty($entry->pod_file)
			) {
				// $valid = false;
			}

			// Transport mode is stored in the custom field
			$mode = strtolower(trim((string) $entry->custom));

			// ADHOC approval file is mandatory for FTL only
			if ($mode === 'ftl' && $entry->freight_type === 'ADHOC' && empty($entry->approval_file)	) 
			{
				$valid = false;
			}

			// Preserve existing response structure
			$results[] = [
				'id'    => $entry->id,
				'valid' => $valid,
			];
		}

		return response()->json($results);
	}

	
/*	public function storeValidatedData(Request $request)
	{
		// Preserve original indexes for correct remark mapping
		$validatedIds = (array) $request->input('validated_ids', []);

		$submittedIds = array_values(array_filter(
			array_map('strval', (array) $request->input('submitted_ids', [])),
			fn($id) => trim($id) !== ''
		));

		$returnedIds = array_values(array_filter(
			array_map('strval', (array) $request->input('returned_ids', [])),
			fn($id) => trim($id) !== ''
		));

		$remarks = (array) $request->input('remark', []);

		$returned_at = date('Y-m-d H:i:s');

		// Check whether at least one valid ID is selected
		$hasSelectedIds = false;

		foreach ($validatedIds as $id) {
			if (trim((string) $id) !== '') {
				$hasSelectedIds = true;
				break;
			}
		}

		if (!$hasSelectedIds) {
			return redirect()->back()->with(
				'error',
				'No records selected.'
			);
		}

		DB::beginTransaction();

		try {

			$created_by = Auth::user()->id;
			$createddate = date('Y-m-d H:i:s');

			foreach ($validatedIds as $index => $id) {

				// Skip empty IDs without changing original indexes
				if (trim((string) $id) === '') {
					continue;
				}

				$entry = Billdata::find($id);

				if (!$entry) {
					continue;
				}

				// Preserve original server-side OCR validation
				// Existing manual flows remain intact when no OCR exists
				$ocrResult = \App\Models\FreightOcrResult::where(
					'billdata_id',
					$entry->id
				)
				->orderByDesc('id')
				->first();

				// Existing OCR Submit restriction
				if (
					$ocrResult &&
					in_array((string) $id, $submittedIds, true) &&
					$ocrResult->status !== 'valid'
				) {
					throw new \RuntimeException(
						'Cannot submit LR ' .
						$entry->lr_no .
						': OCR status is ' .
						$ocrResult->status .
						'. ' .
						$ocrResult->remarks
					);
				}

				// Existing OCR Return restriction
				if (
					$ocrResult &&
					in_array((string) $id, $returnedIds, true) &&
					!in_array(
						$ocrResult->status,
						['invalid', 'valid'],
						true
					)
				) {
					throw new \RuntimeException(
						'Cannot return LR ' .
						$entry->lr_no .
						' while OCR is ' .
						$ocrResult->status
					);
				}

				/*
				 * SUBMITTED
				 */
	/*			if (in_array((string) $id, $submittedIds, true)) {

					$entry->validated_status = 'submitted';
					$entry->submit = 1;
					$entry->f_return = 0;

					$entry->validated_by = $created_by;
					$entry->validated_at = $createddate;

					// Existing email dispatch remains disabled
					// Mail is sent after freight bill approval
					// SendValidatedFreightMailJob::dispatch($entry->id);

				}

				/*
				 * RETURNED
				 */
		/*		elseif (in_array((string) $id, $returnedIds, true)) {

					$entry->validated_status = 'returned';
					$entry->submit = 0;
					$entry->f_return = 1;

					$entry->returned_at = $returned_at;
				}

				// Preserve original row-to-remark mapping
				$entry->validation_remark = $remarks[$index] ?? '';

				$entry->save();
			}

			DB::commit();

			return redirect()->back()->with(
				'success',
				'Records updated successfully. Emails are processing in background.'
			);

		} catch (\Exception $e) {

			DB::rollBack();

			return redirect()->back()->with(
				'error',
				$e->getMessage()
			);
		}
	}
*/

public function storeValidatedData(Request $request)
{
    // Identify Manual or OCR validation
    $request->validate(['validation_mode' => 'required|in:manual,ai',]);
    $validationMode = $request->input('validation_mode');
    $isAiValidation = ($validationMode === 'ai');

    // Preserve original indexes for correct remark mapping
    $validatedIds = (array) $request->input('validated_ids', []);

    $submittedIds = array_values(array_filter(
        array_map('strval', (array) $request->input('submitted_ids', [])),
        fn($id) => trim($id) !== ''
    ));

    $returnedIds = array_values(array_filter(
        array_map('strval', (array) $request->input('returned_ids', [])),
        fn($id) => trim($id) !== ''
    ));

    $remarks = (array) $request->input('remark', []);
    $returned_at = date('Y-m-d H:i:s');

    // Check whether at least one valid ID is selected
    $hasSelectedIds = false;

    foreach ($validatedIds as $id) {
        if (trim((string) $id) !== '') {
            $hasSelectedIds = true;
            break;
        }
    }

    if (!$hasSelectedIds) {
        return redirect()->back()->with(
            'error',
            'Please select at least one freight record before submitting.'
        );
    }

    DB::beginTransaction();

    try {
        $created_by = Auth::user()->id;
        $createddate = date('Y-m-d H:i:s');

        foreach ($validatedIds as $index => $id) {

            // Skip empty IDs without changing original indexes
            if (trim((string) $id) === '') {
                continue;
            }

            $entry = Billdata::find($id);

            if (!$entry) {
                continue;
            }

            // Identify the selected action
            $isSubmitting = in_array(
                (string) $id,
                $submittedIds,
                true
            );

            $isReturning = in_array(
                (string) $id,
                $returnedIds,
                true
            );

            // Skip records without Submit or Return selection
            if (!$isSubmitting && !$isReturning) {
                continue;
            }

            // Prevent conflicting actions
            if ($isSubmitting && $isReturning) {
                throw new \RuntimeException(
                    'Please select either Submit or Return for LR No. ' .
                    $entry->lr_no
                );
            }

            /*
             * OCR VALIDATION
             *
             * Execute this block only when the user has
             * performed OCR/AI validation.
             *
             * Manual validation completely skips this block.
             */
            if ($isAiValidation) {

                $invoiceFile = trim(
                    (string) ($entry->freight_invoice_file ?? '')
                );

                $hasInvoiceFile = ($invoiceFile !== '');

                if (!$hasInvoiceFile) {
                    throw new \RuntimeException(
                        'Invoice document is not uploaded for LR No. ' .
                        $entry->lr_no
                    );
                }

                // Fetch latest OCR result
                $ocrResult = \App\Models\FreightOcrResult::where(
                    'billdata_id',
                    $entry->id
                )
                ->orderByDesc('id')
                ->first();

                if (!$ocrResult) {
                    throw new \RuntimeException(
                        'Automatic invoice verification has not started for LR No. ' .
                        $entry->lr_no .
                        '. Please run AI validation first.'
                    );
                }

                $ocrStatus = strtolower(
                    trim((string) $ocrResult->status)
                );

                $ocrMessages = [
                    'queued' =>
                        'Automatic invoice verification has not started yet. '
                        . 'Please wait a moment and try again. '
                        . 'If the status does not change, contact the administrator.',

                    'processing' =>
                        'The uploaded invoice is currently being verified. '
                        . 'Please wait until verification is completed '
                        . 'before submitting this freight record.',

                    'invalid' =>
                        'The invoice details could not be verified successfully. '
                        . 'Please check the invoice number, invoice date '
                        . 'and freight amount against the uploaded invoice. '
                        . 'Correct any differences and verify again.',

                    'review' =>
                        'This invoice requires manual review. '
                        . 'Please check the uploaded invoice document.',

                    'review_required' =>
                        'This invoice requires manual review. '
                        . 'Please check the uploaded invoice document.',

                    'failed' =>
                        'The system was unable to complete invoice verification. '
                        . 'Please check that the uploaded invoice is clear '
                        . 'and readable, then try verification again. '
                        . 'If the problem continues, contact the administrator.',
                ];

                /*
                 * OCR SUBMIT VALIDATION
                 */
                if ($isSubmitting && $ocrStatus !== 'valid') {

                    $message = $ocrMessages[$ocrStatus]
                        ?? 'Automatic invoice verification is not complete. '
                        . 'Please check the verification result '
                        . 'before submitting this freight record.';

                    throw new \RuntimeException(
                        'Cannot submit LR No. ' .
                        $entry->lr_no .
                        '. ' .
                        $message
                    );
                }

                /*
                 * OCR RETURN VALIDATION
                 */
                if (
                    $isReturning &&
                    !in_array($ocrStatus, ['invalid', 'valid'], true)
                ) {

                    $returnMessages = [
                        'queued' =>
                            'Automatic invoice verification has not started yet. '
                            . 'Please wait until verification is completed '
                            . 'before returning this freight record.',

                        'processing' =>
                            'Invoice verification is currently in progress. '
                            . 'Please wait for the verification process to finish '
                            . 'before returning this record.',

                        'review' =>
                            'This invoice requires manual review. '
                            . 'Please complete the review before returning this record.',

                        'review_required' =>
                            'This invoice requires manual review. '
                            . 'Please complete the review before returning this record.',

                        'failed' =>
                            'Invoice verification could not be completed. '
                            . 'Please resolve the verification issue '
                            . 'before returning this freight record.',
                    ];

                    $message = $returnMessages[$ocrStatus]
                        ?? 'Invoice verification is not complete. '
                        . 'Please check the verification result '
                        . 'before returning this freight record.';

                    throw new \RuntimeException(
                        'Cannot return LR No. ' .
                        $entry->lr_no .
                        '. ' .
                        $message
                    );
                }
            }

            /*
             * SUBMITTED
             *
             * Common functionality for Manual and OCR validation.
             */
            if ($isSubmitting) {

                $entry->validated_status = 'submitted';
                $entry->submit = 1;
                $entry->f_return = 0;

                $entry->validated_by = $created_by;
                $entry->validated_at = $createddate;

                // Existing email dispatch remains disabled
                // Mail is sent after freight bill approval
                // SendValidatedFreightMailJob::dispatch($entry->id);
            }

            /*
             * RETURNED
             *
             * Common functionality for Manual and OCR validation.
             */
            elseif ($isReturning) {

                $entry->validated_status = 'returned';
                $entry->submit = 0;
                $entry->f_return = 1;

                $entry->returned_at = $returned_at;
            }

            // Preserve original row-to-remark mapping
            $entry->validation_remark = $remarks[$index] ?? '';

            $entry->save();
        }

        DB::commit();

        return redirect()->back()->with(
            'success',
            'Records updated successfully.'
        );

    } catch (\Exception $e) {

        DB::rollBack();

        return redirect()->back()->with(
            'error',
            $e->getMessage()
        );
    }
}

		
	public function storeValidatedData(Request $request)
	{
		// Preserve original indexes for correct remark mapping
		$validatedIds = (array) $request->input('validated_ids', []);

		$submittedIds = array_values(array_filter(
			array_map('strval', (array) $request->input('submitted_ids', [])),
			fn($id) => trim($id) !== ''
		));

		$returnedIds = array_values(array_filter(
			array_map('strval', (array) $request->input('returned_ids', [])),
			fn($id) => trim($id) !== ''
		));

		$remarks = (array) $request->input('remark', []);

		$returned_at = date('Y-m-d H:i:s');

		// Check whether at least one valid ID is selected
		$hasSelectedIds = false;

		foreach ($validatedIds as $id) {
			if (trim((string) $id) !== '') {
				$hasSelectedIds = true;
				break;
			}
		}

		if (!$hasSelectedIds) {
			return redirect()->back()->with(
				'error',
				'Please select at least one freight record before submitting.'
			);
		}

		DB::beginTransaction();

		try {

			$created_by = Auth::user()->id;
			$createddate = date('Y-m-d H:i:s');

			foreach ($validatedIds as $index => $id) {

				// Skip empty IDs without changing original indexes
				if (trim((string) $id) === '') {
					continue;
				}

				$entry = Billdata::find($id);

				if (!$entry) {
					continue;
				}

				// Identify the selected action
				$isSubmitting = in_array(
					(string) $id,
					$submittedIds,
					true
				);

				$isReturning = in_array(
					(string) $id,
					$returnedIds,
					true
				);

				/*
				 * CHECK WHETHER AN INVOICE DOCUMENT IS ATTACHED
				 *
				 * A blank database field means no invoice document
				 * was uploaded for this freight record.
				 *
				 * No need to check physical file existence here because
				 * a missing file must not bypass OCR verification.
				 */
				$invoiceFile = trim(
					(string) ($entry->freight_invoice_file ?? '')
				);

				$hasInvoiceFile = ($invoiceFile !== '');

				/*
				 * EXISTING OCR RESULT
				 *
				 * Preserve existing lookup and latest-result logic.
				 */
				$ocrResult = \App\Models\FreightOcrResult::where(
					'billdata_id',
					$entry->id
				)
				->orderByDesc('id')
				->first();

				/*
				 * OCR STATUS MESSAGES
				 *
				 * Display business-friendly messages to the client.
				 * Database OCR status values remain unchanged.
				 */
				$ocrMessages = [

					'queued' =>
						'Automatic invoice verification has not started yet. '
						. 'Please wait a moment and try again. '
						. 'If the status does not change, contact the administrator.',

					'processing' =>
						'The uploaded invoice is currently being verified. '
						. 'Please wait until verification is completed '
						. 'before submitting this freight record.',

					'invalid' =>
						'The invoice details could not be verified successfully. '
						. 'Please check the invoice number, invoice date '
						. 'and freight amount against the uploaded invoice. '
						. 'Correct any differences and verify again.',

					'review' =>
						'This invoice requires manual review. '
						. 'Please check the uploaded invoice document '
						. 'and confirm the invoice details before submitting.',

					'failed' =>
						'The system was unable to complete invoice verification. '
						. 'Please check that the uploaded invoice is clear '
						. 'and readable, then try verification again. '
						. 'If the problem continues, contact the administrator.',

				];

				/*
				 * OCR SUBMIT VALIDATION
				 *
				 * If an invoice file is attached, preserve the
				 * existing requirement for a valid OCR result.
				 *
				 * If no invoice file is attached, skip the OCR
				 * restriction and continue with existing manual
				 * freight validation.
				 */
				if ($isSubmitting && $hasInvoiceFile && $ocrResult && $ocrResult->status !== 'valid') 
				{

					$ocrStatus = strtolower(trim((string) $ocrResult->status));

					$message = $ocrMessages[$ocrStatus]
						?? 'Automatic invoice verification is not complete. '
						. 'Please check the verification result '
						. 'before submitting this freight record.';

					throw new \RuntimeException(
						'Cannot submit LR No. ' .
						$entry->lr_no .
						'. ' .
						$message
					);
				}

				/*
				 * OCR RETURN VALIDATION
				 *
				 * Preserve the existing OCR Return restriction
				 * when an invoice document is attached.
				 *
				 * No invoice document:
				 * Existing manual Return workflow remains available.
				 */
				if ($isReturning && $hasInvoiceFile && $ocrResult && !in_array($ocrResult->status,['invalid', 'valid'],true)) {

					$ocrStatus = strtolower( trim((string) $ocrResult->status));

					$returnMessages = [

						'queued' =>'Automatic invoice verification has not started yet. Please wait until verification is completed. before returning this freight record.',

						'processing' => 'Invoice verification is currently in progress. Please wait for the verification process to finish before returning this record.',

						'review' =>'This invoice requires manual review. Please complete the review before returning this freight record.',

						'failed' =>'Invoice verification could not be completed. Please resolve the verification issue before returning this freight record.',

					];

					$message = $returnMessages[$ocrStatus] ?? 'Invoice verification is not complete. Please check the verification result before returning this freight record.';

					throw new \RuntimeException(
						'Cannot return LR No. ' .
						$entry->lr_no .
						'. ' .
						$message
					);
				}

				/*
				 * SUBMITTED
				 *
				 * Existing functionality preserved.
				 */
				if ($isSubmitting) {

					$entry->validated_status = 'submitted';
					$entry->submit = 1;
					$entry->f_return = 0;

					$entry->validated_by = $created_by;
					$entry->validated_at = $createddate;

					// Existing email dispatch remains disabled
					// Mail is sent after freight bill approval
					// SendValidatedFreightMailJob::dispatch($entry->id);

				}

				/*
				 * RETURNED
				 *
				 * Existing functionality preserved.
				 */
				elseif ($isReturning) {

					$entry->validated_status = 'returned';
					$entry->submit = 0;
					$entry->f_return = 1;

					$entry->returned_at = $returned_at;
				}

				/*
				 * Preserve original row-to-remark mapping
				 */
				$entry->validation_remark = $remarks[$index] ?? '';

				$entry->save();
			}

			DB::commit();

			return redirect()->back()->with(
				'success',
				'Records updated successfully. Emails are processing in background.'
			);

		} catch (\Exception $e) {

			DB::rollBack();

			return redirect()->back()->with(
				'error',
				$e->getMessage()
			);
		}
	}


	private function freightHistorySnapshot(Billdata $entry): array
	{
		return $entry->only([
			'vendor_code', 'freight_invoice_no', 'freight_invoice_date', 'freight_amount',
			'freight_invoice_file', 'pod_file', 'approval_file', 'lr_no', 'ref2', 'ref3',
			'validated_status', 'submit', 'f_return', 'validation_remark', 'returned_at',
			'validated_at', 'validated_by',
		]);
	}

	private function recordFreightHistory(Billdata $entry, string $action, array $old, ?string $remark, ?int $actor): void
	{
		FreightValidationHistory::create([
			'billdata_id' => $entry->id, 'action' => $action,
			'old_status' => $old['validated_status'] ?? null,
			'new_status' => $entry->validated_status,
			'remarks' => $remark, 'old_values' => $old,
			'new_values' => $this->freightHistorySnapshot($entry),
			'action_by' => $actor, 'action_by_role' => 'admin',
		]);
	}

	public function freightValidationHistory($id)
	{
		Billdata::findOrFail($id);
		return response()->json(FreightValidationHistory::where('billdata_id', $id)
			->orderByDesc('id')->get());
	}

	//Update ReturnedFreight//////
	
	/*public function updateReturnedFreightAjax(Request $request)
	{
		$request->validate([
			'id'                   => 'required|exists:bill_data_upload,id',
			'freight_invoice_no'   => 'required',
			'freight_invoice_date' => 'required|date',
			'freight_amount'       => 'required|numeric|min:1',

			'freight_invoice_file' => 'nullable|file|mimes:pdf,jpg,jpeg,png|max:2048',
			'pod_file'             => 'nullable|file|mimes:pdf,jpg,jpeg,png|max:2048',

		],[
			'freight_invoice_file.max' => 'Invoice file size cannot exceed 2 MB.',
			'freight_invoice_file.mimes' => 'Invoice file must be PDF, JPG, JPEG or PNG.',

			'pod_file.max' => 'POD file size cannot exceed 2 MB.',
			'pod_file.mimes' => 'POD file must be PDF, JPG, JPEG or PNG.',
		]);

		try {
			$entry = Billdata::findOrFail($request->id);
			if ($entry->validated_status !== 'returned') {
				return response()->json(['status' => false, 'message' => 'Only returned bills can be corrected.'], 422);
			}
			$old = $this->freightHistorySnapshot($entry);

			$entry->freight_invoice_no = $request->freight_invoice_no;

			$entry->freight_invoice_date = $request->freight_invoice_date;

			$entry->freight_amount = $request->freight_amount;

			if ($request->hasFile('freight_invoice_file')) {
				$file = $request->file('freight_invoice_file');
				$filename = time().'_invoice_'.$file->getClientOriginalName();
				$file->move(public_path('uploads/invoice'), $filename);
				$entry->freight_invoice_file = 'uploads/invoice/'.$filename;
			}

			if ($request->hasFile('pod_file')) {
				$file = $request->file('pod_file');
				$filename = time().'_pod_'.$file->getClientOriginalName();
				$file->move(public_path('uploads/pod'), $filename);
				$entry->pod_file = 'uploads/pod/'.$filename;
			}

			

			$entry->validated_status = null;
			$entry->submit = null;
			$entry->f_return = null;
			$entry->validation_remark = null;

			DB::transaction(function () use ($entry, $old) {
				$entry->save();
				$this->recordFreightHistory($entry, 'corrected', $old, 'Returned bill corrected; ready for revalidation.', Auth::guard('admin')->id());
			});

			return response()->json([
				'status' => true,
				'message' => 'Returned item updated successfully and moved back to validation list.'
			]);

		} catch (\Exception $e) {
			return response()->json([
				'status' => false,
				'message' => $e->getMessage()
			], 500);
		}
	}
*/

	
	public function updateReturnedFreightAjax(Request $request)
	{
		$request->validate([
			'id' => 'required|exists:bill_data_upload,id',

			'freight_invoice_no' => 'required',
			'freight_invoice_date' => 'required|date',
			'freight_amount' => 'required|numeric|min:1',

			'freight_invoice_file' =>
				'nullable|file|mimes:pdf,jpg,jpeg,png|max:2048',

			'pod_file' =>
				'nullable|file|mimes:pdf,jpg,jpeg,png|max:2048',

		], [
			'freight_invoice_file.max' =>
				'Invoice file size cannot exceed 2 MB.',

			'freight_invoice_file.mimes' =>
				'Invoice file must be PDF, JPG, JPEG or PNG.',

			'pod_file.max' =>
				'POD file size cannot exceed 2 MB.',

			'pod_file.mimes' =>
				'POD file must be PDF, JPG, JPEG or PNG.',
		]);

		try {

			$entry = Billdata::findOrFail($request->id);

			// Update freight invoice details
			$entry->freight_invoice_no =
				$request->freight_invoice_no;

			$entry->freight_invoice_date =
				$request->freight_invoice_date;

			$entry->freight_amount =
				$request->freight_amount;

			/*
			 * UPDATE INVOICE FILE
			 */
			if ($request->hasFile('freight_invoice_file')) {

				$file = $request->file('freight_invoice_file');

				$filename = time() .
					'_invoice_' .
					$file->getClientOriginalName();

				$file->move(
					public_path('uploads/invoice'),
					$filename
				);

				$entry->freight_invoice_file =
					'uploads/invoice/' . $filename;
			}

			/*
			 * UPDATE POD FILE
			 */
			if ($request->hasFile('pod_file')) {

				$file = $request->file('pod_file');

				$filename = time() .
					'_pod_' .
					$file->getClientOriginalName();

				$file->move(
					public_path('uploads/pod'),
					$filename
				);

				$entry->pod_file =
					'uploads/pod/' . $filename;
			}

			/*
			 * RESET VALIDATION STATUS
			 * Existing functionality preserved
			 */
			$entry->validated_status = null;
			$entry->submit = null;
			$entry->f_return = null;
			$entry->validation_remark = null;

			$entry->save();

			return response()->json([
				'status' => true,
				'message' =>
					'Returned item updated successfully and moved back to validation list.'
			]);

		} catch (\Exception $e) {

			return response()->json([
				'status' => false,
				'message' => $e->getMessage()
			], 500);
		}
	}

	public function upload(Request $request)
    {
        $request->validate([
            'file' => 'required|file|max:2048',
            'lr_no' => 'required|string',
            'type' => 'required|in:invoice,pod,approval'
        ]);

		 $id = $request->id;

		$bill = Billdata::find($id);
		if (!$bill) {
			return response()->json(['status' => 'not_found'], 404);
		}
		
        $lr_no = preg_replace('/[^a-zA-Z0-9_\-]/', '_', $request->lr_no); // Sanitize
        $type = $request->type;

        $uploadPath = public_path("uploads/{$type}");
        $file = $request->file('file');
        $originalName = $file->getClientOriginalName();

        $filename = $lr_no . '_' . time() . '_' . $originalName;
        $file->move($uploadPath, $filename);
		
		$fieldMap = [
        'invoice' => 'freight_invoice_file',
        'pod' => 'pod_file',
        'approval' => 'approval_file',
		];
		$field = $fieldMap[$type];

		// Delete old file if exists
		if (!empty($bill->$field)) {
			$oldPath = public_path("uploads/{$type}/" . $bill->$field);
			if (file_exists($oldPath)) {
				unlink($oldPath);
			}
		}

		$bill->$field = "uploads/{$type}/".$filename;
		$bill->save();


        return response()->json(['status' => 'success', 'filename' => $filename]);
    }

    public function delete(Request $request)
    {
        $request->validate([
			'id'=>'required',
            'filename' => 'required',
            'type' => 'required|in:invoice,pod,approval'
        ]);
		

		$type = $request->type;
		$id = $request->id;

		$bill = Billdata::find($id);
		
		if (!$bill) {
			return response()->json(['status' => 'not_found'], 404);
		}
		
		 $fieldMap = [
        'invoice' => 'freight_invoice_file',
        'pod' => 'pod_file',
        'approval' => 'approval_file',
		];
		$field = $fieldMap[$type];

        $filePath = public_path($request->filename);

        if (file_exists($filePath)) {
			
            unlink($filePath);
			$bill->$field = null;
			$bill->save();
            return response()->json(['status' => 'deleted']);
        }

       // return response()->json(['status' => 'not_found'], 404);
    }
	
	public function bulkDelete(Request $request)
	{
		$request->validate([
			'ids' => 'required|array',
			'ids.*' => 'integer|exists:bill_data_upload,id',
		]);

		Billdata::whereIn('id', $request->ids)->delete();

		return redirect()->back()->with('success', 'Selected freight shipment records deleted successfully.');
	}
	
	//Approve / Reject Validated and submitted Freight
	private function freightApprovalBaseQuery()
	{
		return DB::table('bill_data_upload as b')
			->leftJoin('freight_bill_approval_histories as fah', function ($join) {
				$join->on('fah.bill_data_id', '=', 'b.id')
					->whereRaw('fah.id = (
						SELECT MAX(h2.id)
						FROM freight_bill_approval_histories h2
						WHERE h2.bill_data_id = b.id
					)');
			})
			->select([
				'b.id',
				'b.created_at',
				'b.s5_consignor_short_name_and_location',
				'b.d5_consignor_short_name_and_location',
				'b.ref1',
				'b.truck_type',
				'b.lr_no',
				'b.lr_cn_date',
				'b.ref2',
				'b.freight_invoice_no',
				'b.freight_invoice_date',
				'b.freight_amount',
				'b.freight_invoice_file',
				'b.pod_file',
				'b.approval_file',
				'b.validated_status',
				'b.submit',
				'b.f_return',
				'b.validation_remark',
				'b.vendor_name',
				'fah.status as approval_status',
				'fah.remark as approval_remark',
				'fah.action_by as approved_by',
				'fah.created_at as approved_at',
			])
			->where('b.validated_at', '>=', '2026-10-05 00:00:00')
			->whereNotNull('b.freight_invoice_no')
			->where('b.freight_invoice_no', '!=', '')
			->whereNotNull('b.freight_invoice_date')
			->whereNotNull('b.freight_amount');
	}

	private function applyFreightApprovalFilters($query, Request $request)
	{
		$search = trim((string) $request->input('search', ''));

		if ($search !== '') {
			$query->where(function ($q) use ($search) {
				$q->where('b.vendor_name', 'like', '%'.$search.'%')
					->orWhere('b.lr_no', 'like', '%'.$search.'%')
					->orWhere('b.freight_invoice_no', 'like', '%'.$search.'%')
					->orWhere('b.ref1', 'like', '%'.$search.'%')
					->orWhere('b.ref2', 'like', '%'.$search.'%');
			});
		}

		if ($request->filled('vendor_name')) {
			$query->where('b.vendor_name', 'like', '%'.trim($request->vendor_name).'%');
		}

		if ($request->filled('lr_no')) {
			$query->where('b.lr_no', 'like', '%'.trim($request->lr_no).'%');
		}

		if ($request->filled('invoice_no')) {
			$query->where('b.freight_invoice_no', 'like', '%'.trim($request->invoice_no).'%');
		}

		if ($request->filled('date_from')) {
			$query->whereDate('b.created_at', '>=', $request->date_from);
		}

		if ($request->filled('date_to')) {
			$query->whereDate('b.created_at', '<=', $request->date_to);
		}

		$sortColumns = [
			'created_at' => 'b.created_at',
			'consignor' => 'b.s5_consignor_short_name_and_location',
			'destination' => 'b.d5_consignor_short_name_and_location',
			'ref1' => 'b.ref1',
			'vendor_name' => 'b.vendor_name',
			'lr_no' => 'b.lr_no',
			'lr_date' => 'b.lr_cn_date',
			'truck_type' => 'b.truck_type',
			'ref2' => 'b.ref2',
			'invoice_no' => 'b.freight_invoice_no',
			'invoice_date' => 'b.freight_invoice_date',
			'amount' => 'b.freight_amount',
			'status' => 'b.validated_status',
		];

		$sortBy = (string) $request->input('sort_by', 'created_at');
		$sortOrder = strtolower((string) $request->input('sort_order', 'desc'));

		if (!array_key_exists($sortBy, $sortColumns)) {
			$sortBy = 'created_at';
		}

		if (!in_array($sortOrder, ['asc', 'desc'], true)) {
			$sortOrder = 'desc';
		}

		return $query
			->orderBy($sortColumns[$sortBy], $sortOrder)
			->orderBy('b.id', 'desc');
	}

	private function freightApprovalTabCounts()
	{
		$pendingCount = DB::table('bill_data_upload as b')
			->where('b.validated_at', '>=', '2026-10-05 00:00:00')
			->whereNotNull('b.freight_invoice_no')
			->where('b.freight_invoice_no', '!=', '')
			->whereNotNull('b.freight_invoice_date')
			->whereNotNull('b.freight_amount')
			->where('b.submit', 1)
			->where(function ($q) {
				$q->whereNull('b.f_return')->orWhere('b.f_return', 0);
			})
			->whereNotExists(function ($q) {
				$q->selectRaw('1')
					->from('freight_bill_approval_histories as h')
					->whereColumn('h.bill_data_id', 'b.id');
			})
			->count();

		$approvedCount = DB::table('bill_data_upload as b')
			->join('freight_bill_approval_histories as fah', function ($join) {
				$join->on('fah.bill_data_id', '=', 'b.id')
					->whereRaw('fah.id = (
						SELECT MAX(h2.id)
						FROM freight_bill_approval_histories h2
						WHERE h2.bill_data_id = b.id
					)');
			})
			->where('b.validated_at', '>=', '2026-10-05 00:00:00')
			->whereNotNull('b.freight_invoice_no')
			->where('b.freight_invoice_no', '!=', '')
			->whereNotNull('b.freight_invoice_date')
			->whereNotNull('b.freight_amount')
			->where('fah.status', 'approved')
			->count();

		return compact('pendingCount', 'approvedCount');
	}

	public function freight_info_approve_reject(Request $request)
	{
		$request->validate([
			'search' => 'nullable|string|max:255',
			'vendor_name' => 'nullable|string|max:255',
			'lr_no' => 'nullable|string|max:255',
			'invoice_no' => 'nullable|string|max:255',
			'date_from' => 'nullable|date',
			'date_to' => 'nullable|date|after_or_equal:date_from',
			'sort_by' => 'nullable|in:created_at,consignor,destination,ref1,vendor_name,lr_no,lr_date,truck_type,ref2,invoice_no,invoice_date,amount,status',
			'sort_order' => 'nullable|in:asc,desc',
			'per_page' => 'nullable|integer|in:10,25,50,100,200',
		]);

		$title = 'Freight Bill Approve / Reject';
		$pagetitle = $title.' Listing';
		$perPage = (int) $request->input('per_page', 25);

		$query = $this->freightApprovalBaseQuery()
			->where('b.submit', 1)
			->where(function ($q) {
				$q->whereNull('b.f_return')->orWhere('b.f_return', 0);
			})
			->whereNull('fah.id');

		$entries = $this->applyFreightApprovalFilters($query, $request)
			->paginate($perPage)
			->withQueryString();

		$counts = $this->freightApprovalTabCounts();
		$pendingCount = $counts['pendingCount'];
		$approvedCount = $counts['approvedCount'];

		return view('admin.billdata.freight_info_approve_reject', compact(
			'title',
			'pagetitle',
			'entries',
			'perPage',
			'pendingCount',
			'approvedCount'
		));
	}

	public function freight_info_approved(Request $request)
	{
		$request->validate([
			'search' => 'nullable|string|max:255',
			'vendor_name' => 'nullable|string|max:255',
			'lr_no' => 'nullable|string|max:255',
			'invoice_no' => 'nullable|string|max:255',
			'date_from' => 'nullable|date',
			'date_to' => 'nullable|date|after_or_equal:date_from',
			'sort_by' => 'nullable|in:created_at,consignor,destination,ref1,vendor_name,lr_no,lr_date,truck_type,ref2,invoice_no,invoice_date,amount,status',
			'sort_order' => 'nullable|in:asc,desc',
			'per_page' => 'nullable|integer|in:10,25,50,100,200',
		]);

		$title = 'Approved Freight Bills';
		$pagetitle = $title.' Listing';
		$perPage = (int) $request->input('per_page', 25);

		$query = $this->freightApprovalBaseQuery()
			->where('fah.status', 'approved');

		$approvedentries = $this->applyFreightApprovalFilters($query, $request)
			->paginate($perPage)
			->withQueryString();

		$counts = $this->freightApprovalTabCounts();
		$pendingCount = $counts['pendingCount'];
		$approvedCount = $counts['approvedCount'];

		return view('admin.billdata.freight_info_approved', compact(
			'title',
			'pagetitle',
			'approvedentries',
			'perPage',
			'pendingCount',
			'approvedCount'
		));
	}
	
	//// Approve / Reject freight storeValidatedData

	public function freight_info_approve_reject_store(Request $request)
	{
		$request->validate([
			'selected_ids' => 'required|array|min:1',
			'selected_ids.*' => 'required|integer|distinct|exists:bill_data_upload,id',
			'action' => 'required|in:approve,reject',
			'remarks' => 'nullable|array',
			'remarks.*' => 'nullable|string|max:2000',
		]);

		$selectedIds = $request->input('selected_ids', []);
		$remarks = $request->input('remarks', []);
		$action = $request->input('action');
		$adminId = Auth::guard('admin')->id();

		// Rejection remark is mandatory for every selected bill.
		if ($action === 'reject') {
			foreach ($selectedIds as $billId) {
				if (trim((string) ($remarks[$billId] ?? '')) === '') {
					return redirect()->back()
						->withInput()
						->with('error', 'Please enter a rejection remark for every selected freight bill.');
				}
			}
		}

		$approvedBillIds = [];
		$processed = 0;

		try {
			DB::transaction(function () use ($selectedIds, $remarks, $action, $adminId, &$approvedBillIds, &$processed) {
				foreach ($selectedIds as $billId) {
					// Lock the bill to prevent simultaneous approval/rejection.
					$entry = Billdata::where('id', $billId)
						->where('submit', 1)
						->where(function ($query) {
							$query->whereNull('f_return')->orWhere('f_return', 0);
						})
						->lockForUpdate()
						->first();

					if (!$entry) {
						continue;
					}

					// Prevent duplicate approval or rejection.
					$latestHistory = FreightBillApprovalHistory::where('bill_data_id', $entry->id)
						->orderByDesc('id')
						->first();

					if ($latestHistory) {
						continue;
					}

					$status = $action === 'approve' ? 'approved' : 'rejected';
					$remark = trim((string) ($remarks[$billId] ?? ''));

					// Save approval/rejection history without modifying bill_data_upload.
					FreightBillApprovalHistory::create([
						'bill_data_id' => $entry->id,
						'status' => $status,
						'remark' => $remark !== '' ? $remark : null,
						'action_by' => $adminId,
					]);
					$this->recordFreightHistory($entry, $status, $this->freightHistorySnapshot($entry), $remark, $adminId);

					// Collect only approved bills for email dispatch.
					if ($action === 'approve') {
						$approvedBillIds[] = $entry->id;
					}

					$processed++;
				}
			});

		} catch (\Exception $e) {
			Log::error('Freight bill approve/reject error: '.$e->getMessage());

			return redirect()->back()->with(
				'error',
				'Unable to process freight bills. Please try again.'
			);
		}

		if ($processed === 0) {
			return redirect()->back()->with(
				'error',
				'Selected freight bills have already been processed or are not available for approval.'
			);
		}

		// Send existing freight email only for approved bills, after DB commit.
		$emailDispatchFailed = false;

		foreach ($approvedBillIds as $approvedBillId) {
			try {
				SendValidatedFreightMailJob::dispatch($approvedBillId);
			} catch (\Exception $e) {
				$emailDispatchFailed = true;

				Log::error('Approved freight bill email dispatch failed', [
					'bill_id' => $approvedBillId,
					'error' => $e->getMessage(),
				]);
			}
		}

		$message = $processed.' freight bill(s) '.($action === 'approve' ? 'approved' : 'rejected').' successfully.';

		if ($emailDispatchFailed) {
			return redirect()->back()->with(
				'error',
				$message.' However, some email jobs could not be dispatched. Please check the logs.'
			);
		}

		return redirect()->back()->with('success', $message);
	}
}
