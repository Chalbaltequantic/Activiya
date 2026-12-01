<?php

namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use App\Models\VendorPod;
use App\Models\VendorPodUpload;
use App\Jobs\ProcessVendorPodJob;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Str;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Facades\Validator;
use App\Services\PodImageCompressionService;

class VendorPodController extends Controller
{
	public function __construct()
    {
        $this->middleware('auth:admin');     
    }

   private function isAdmin(): bool
    {
		 $user = Auth::guard('admin')->user();
		if (!$user) {
			return false;
		}
		return (int) $user->role_id === 1;
    }

    private function vendorCode(): ?string
	{
		$user = Auth::guard('admin')->user();
		
		if (!$user) {
			abort(401, 'Please login first.');
		}

		// Admin does not require a vendor code.
		if ((int) $user->role_id === 1) {
			return null;
		}

		$code = trim((string) ($user->vendor_code ?? ''));

		if ($code === '') {
			abort(403, 'Vendor code is not mapped to your login.');
		}

		return $code;
	}

    private function allowedQuery()
    {
        return $this->isAdmin()
            ? VendorPod::query()
            : VendorPod::where('vendor_code', $this->vendorCode());
    }

    private function normalizedLr(string $lr): string
    {
        return mb_strtoupper(trim($lr), 'UTF-8');
    }

  	
	public function index(Request $request)
	{
		$title = 'Vendor POD Upload';
		$pagetitle = 'Vendor POD Upload';

		$isAdmin = $this->isAdmin();

		$query = VendorPod::query();

		if (!$isAdmin) {
			$vendorCode = $this->vendorCode();

			$query->where('vendor_code', $vendorCode);
		}

		if ($request->filled('search')) {
            $term = $request->input('search');
            $query->where(function ($q) use ($term) { $q->where('invoice_no','like','%'.$term.'%')->orWhere('lr_no','like','%'.$term.'%'); });
        }
        if ($isAdmin && $request->filled('vendor_code')) $query->where('vendor_code',$request->input('vendor_code'));
        $entries = $query->latest()->paginate(20)->withQueryString();
        $uploads = $this->uploadQuery()->latest()->paginate(20, ['*'], 'upload_page')->withQueryString();

		return view('admin.vendor_pod.index', compact(
			'title',
			'pagetitle',
			'entries',
            'uploads',
			'isAdmin'
		));
	}

    public function store(Request $request)
    {
        abort_if($this->isAdmin(), 403, 'Only vendor accounts can upload new PODs.');
        $vendorCode = $this->vendorCode();

        $request->validate([
            'data' => ['required', 'array', 'max:20'],
            'data.*' => ['array'],
            'data.*.invoice_no' => ['nullable','string','max:100'],
            'data.*.lr_no' => ['nullable','string','max:100'],
            'mobile_action' => ['nullable', 'in:submit,next'],
        ]);

        $mobileAction = $request->input('mobile_action');
        if ($mobileAction) {
            $request->validate(['data' => ['required', 'array', 'size:1'], 'data.0' => ['required', 'array']]);
        }
        $rows = $request->input('data', []);
        $inserted = 0;
        $uploadIds = [];
        $skipped = [];
        $seenLrs = [];

        // Each row is independent. An invalid row does not roll back successful rows.
        for ($i = 0; $i < 20; $i++) {
            $row = is_array($rows[$i] ?? null) ? $rows[$i] : [];
            $invoice = trim((string) ($row['invoice_no'] ?? ''));
            $lr = trim((string) ($row['lr_no'] ?? ''));
            $front = $request->file("data.{$i}.pod_front");
            $back = $request->file("data.{$i}.pod_back");
            $other = $request->file("data.{$i}.other_document");

            // Completely empty rows are ignored silently.
            if ($invoice === '' && $lr === '' && !$front && !$back && !$other) {
                continue;
            }

            $validator = Validator::make([
                'invoice_no' => $invoice,
                'lr_no' => $lr,
                'pod_front' => $front,
                'pod_back' => $back,
                'other_document' => $other,
            ], [
                'invoice_no' => ['required', 'string', 'max:100'],
                'lr_no' => ['required', 'string', 'max:100'],
                'pod_front' => ['required', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
                'pod_back' => ['required', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
                'other_document' => ['nullable', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
            ]);

            if ($validator->fails()) {
                $skipped[] = 'Row ' . ($i + 1) . ': ' . implode('; ', $validator->errors()->all());
                continue;
            }

            $lrKey = $this->normalizedLr($lr);
            if (isset($seenLrs[$lrKey]) || VendorPod::withTrashed()->where('lr_no_key', $lrKey)->exists()) {
                $skipped[] = 'Row ' . ($i + 1) . ': LR/CN number already uploaded or repeated in this submission.';
                continue;
            }
            $seenLrs[$lrKey] = true;

            $paths = [];
            try {
                foreach (['pod_front'=>$front,'pod_back'=>$back,'other_document'=>$other] as $field=>$file) {
                    if (!$file) continue;
                    if ($file->getMimeType() === 'application/pdf' && $file->getSize() > PodImageCompressionService::MAX_BYTES) throw new \DomainException('PDF exceeds 2 MB.');
                    $path = $file->storeAs('vendor-pod-staging', (string) Str::uuid(), 'local');
                    if (!$path) throw new \RuntimeException('Temporary storage failed.');
                    $paths[$field] = $path;
                }
                // Database queue must use the same database connection as this transaction.
                $upload = DB::transaction(function () use ($vendorCode,$invoice,$lr,$lrKey,$paths) {
                    $upload = VendorPodUpload::create(['vendor_code'=>$vendorCode,'invoice_no'=>$invoice,'lr_no'=>$lr,'lr_no_key'=>$lrKey,'uploaded_by'=>Auth::guard('admin')->id(),'files'=>$paths,'status'=>'pending']);
                   // ProcessVendorPodJob::dispatch($upload->id)->onConnection('database')->onQueue('vendor-pod')->beforeCommit();
				   
				   ProcessVendorPodJob::dispatch($upload->id)->afterCommit();
                    return $upload;
                });
                $uploadIds[] = $upload->id;
                $inserted++;
            } catch (\Throwable $e) {
                Storage::disk('local')->delete(array_values($paths));
                unset($seenLrs[$lrKey]);
                report($e);
                $skipped[] = 'Row '.($i+1).': '.($e instanceof \DomainException ? $e->getMessage() : 'Upload not accepted. LR may already be queued or uploaded.');
            }
        }
        $message = $inserted.' POD record(s) received for background processing.';
        if ($request->expectsJson()) {
            return response()->json(['message'=>$inserted ? $message : 'No POD records accepted.','ids'=>$uploadIds,'errors'=>$skipped], $inserted ? 202 : 422);
        }

        if ($mobileAction) {
            if ($inserted === 1) {
                return redirect()->route('admin.vendor-pods.index', ['tab' => $mobileAction === 'submit' ? 'list' : 'upload'])
                    ->with('success', 'Your POD data has been received for background processing.');
            }
            return redirect()->route('admin.vendor-pods.index', ['tab' => 'upload'])
                ->withErrors($skipped ?: ['Please complete the mandatory POD fields.'])
                ->withInput($request->only('data'));
        }
        return redirect()->route('admin.vendor-pods.index', ['tab' => 'upload'])
            ->with('success', $message)
            ->with('rowErrors', $skipped);
    }

    private function uploadQuery()
    {
        return $this->isAdmin() ? VendorPodUpload::query() : VendorPodUpload::where('vendor_code', $this->vendorCode());
    }
    public function status(Request $request)
    {
        $data = $request->validate(['ids'=>'required|array|max:100','ids.*'=>'integer']);
        return response()->json($this->uploadQuery()->whereIn('id',$data['ids'])->get(['id','status','progress','error','vendor_pod_id']));
    }

	public function file(int $id, string $type)
	{
		$pod = $this->allowedQuery()->findOrFail($id);
		$columns = [
			'front' => 'pod_front_path',
			'back'  => 'pod_back_path',
			'other' => 'other_document_path',
		];
		abort_unless(isset($columns[$type]), 404);
		$path = $pod->{$columns[$type]};

		abort_unless($path && Storage::disk('vendor_pods')->exists($path), 404, 'File not found.');

		return Storage::disk('vendor_pods')->response($path,
			basename($path),
			[
				'Content-Disposition' => 'inline; filename="' . basename($path) . '"',
				'X-Content-Type-Options' => 'nosniff',
			]
		);
	}

	
	
	
	

    public function update(Request $request, int $id, PodImageCompressionService $compression)
    {
        abort_unless($this->isAdmin(), 403);
        $pod = VendorPod::findOrFail($id);
        $request->validate([
            'invoice_no' => ['required', 'string', 'max:100'],
            'pod_front' => ['nullable', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
            'pod_back' => ['nullable', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
            'other_document' => ['nullable', 'file', 'mimes:jpg,jpeg,png,webp,pdf', 'max:' . PodImageCompressionService::MAX_INPUT_KB],
        ]);

        $changes = ['invoice_no' => trim((string) $request->invoice_no), 'updated_by' => Auth::guard('admin')->id()];
        $newPaths = [];
        $oldPaths = [];
        try {
            foreach (['pod_front' => 'front', 'pod_back' => 'back', 'other_document' => 'other'] as $field => $folder) {
                if (!$request->hasFile($field)) continue;
                $column = $field . '_path';
                $newPaths[$column] = $compression->store($request->file($field), $folder);
                if (!$newPaths[$column]) {
                    throw new \RuntimeException('Document storage failed.');
                }
                $oldPaths[$column] = $pod->{$column};
                $changes[$column] = $newPaths[$column];
            }
            $pod->update($changes);
        } catch (\Throwable $e) {
            foreach ($newPaths as $path) if ($path) Storage::disk('vendor_pods')->delete($path);
            if ($e instanceof \DomainException) return back()->withErrors([$e->getMessage()])->withInput();
            throw $e;
        }
        foreach ($oldPaths as $path) if ($path) Storage::disk('vendor_pods')->delete($path);
        return back()->with('success', 'POD updated successfully.');
    }

    public function destroy(int $id)
    {
        abort_unless($this->isAdmin(), 403);
        $pod = VendorPod::findOrFail($id);
        $pod->deleted_by = Auth::guard('admin')->id();
        $pod->save();
        $pod->delete(); // Soft delete; LR number remains permanently reserved.
        return back()->with('success', 'POD deleted from listing. LR number cannot be uploaded again.');
    }
}
