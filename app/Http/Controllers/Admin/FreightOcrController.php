<?php
namespace App\Http\Controllers\Admin;

use App\Http\Controllers\Controller;
use App\Jobs\ProcessFreightOcr;
use App\Models\Billdata;
use App\Models\FreightOcrBatch;
use App\Models\FreightOcrResult;
use App\Services\FreightAgenticService;
use Illuminate\Database\QueryException;
use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;

class FreightOcrController extends Controller
{
    public function __construct()
    {
        $this->middleware('auth:admin');
    }

   public function start(Request $request)
	{
		$data = $request->validate([
			'ids' => 'required|array|min:1|max:1000',
			'ids.*' => 'required|integer|distinct'
		]);

		$ids = $data['ids'];
		$userId = auth('admin')->id();

		$batch = DB::transaction(function () use ($ids, $userId) {
			$bills = Billdata::whereIn('id', $ids)
				->where(function ($q) {
					$q->whereNull('submit')->orWhere('submit', 0);
				})
				->where(function ($q) {
					$q->whereNull('f_return')->orWhere('f_return', 0);
				})
				->orderBy('id')
				->lockForUpdate()
				->get();

			if ($bills->count() !== count($ids)) {
				abort(422, 'Some selected bills are missing, submitted or returned.');
			}

			// A selected bill may already be queued from another browser or user.
			if (FreightOcrResult::whereIn('billdata_id', $ids)
				->whereIn('status', ['queued', 'processing'])->exists()) {
				abort(409, 'One or more selected bills are already being validated. Please wait for the existing batch.');
			}

			$batch = FreightOcrBatch::create([
				'created_by' => $userId,
				'total' => $bills->count(),
				'status' => 'processing'
			]);

			$pendingCount = 0;

			foreach ($bills as $bill) {
				$invoiceFile = trim((string) $bill->freight_invoice_file);

				// Check whether an invoice document has been uploaded.
				if ($invoiceFile === '' || strtoupper($invoiceFile) === 'NA') {
					$message = 'Freight invoice document is not uploaded.';

					FreightOcrResult::create([
						'batch_id' => $batch->id,
						'billdata_id' => $bill->id,
						'status' => 'invalid',
						'remarks' => $message,
						'reasons' => [$message]
					]);

					$bill->validated_at = now();
					$bill->validated_by = $userId;
					$bill->validation_remark = $message;
					$bill->save();

					continue;
				}

				// Dispatch OCR only for records with an invoice filename.
				$result = FreightOcrResult::create([
					'batch_id' => $batch->id,
					'billdata_id' => $bill->id,
					'status' => 'queued'
				]);

				ProcessFreightOcr::dispatch($result->id)->afterCommit();

				$pendingCount++;
			}

			// Complete the batch immediately if no OCR jobs are required.
			if ($pendingCount === 0) {
				$batch->update([
					'status' => 'completed'
				]);
			}

			return $batch;
		});

		return response()->json([
			'batch_id' => $batch->id,
			'total' => $batch->total,
			'status' => $batch->status
		], 202);
	}

    public function status(FreightOcrBatch $batch, Request $request)
    {
        if ((int) $batch->created_by !== (int) auth('admin')->id()) {
            abort(403);
        }
        // Calculate counts from the same snapshot returned to the browser.
        $results = $batch->results()->orderBy('id')->get(['id', 'billdata_id', 'status', 'remarks', 'reasons', 'updated_at']);
        $counts = $results->countBy('status');
        $done = (int) ($counts['valid'] ?? 0) + (int) ($counts['invalid'] ?? 0) + (int) ($counts['review_required'] ?? 0) + (int) ($counts['failed'] ?? 0);
        $finished = $done >= $batch->total;
        if ($finished && $batch->status !== 'completed') {
            $batch->update(['status' => 'completed']);
        }
        return response()->json(['batch_id' => $batch->id, 'total' => $batch->total, 'completed' => $done, 'finished' => $finished, 'counts' => (object) $counts->all(), 'results' => $results]);
    }

    public function retry(FreightOcrBatch $batch)
    {
        if ((int) $batch->created_by !== (int) auth('admin')->id()) {
            abort(403);
        }
        $retried = DB::transaction(function () use ($batch) {
            $billIds = $batch->results()->where('status', 'failed')->pluck('billdata_id');
            $bills = Billdata::whereIn('id', $billIds)->orderBy('id')->lockForUpdate()->get()->keyBy('id');
            $failed = $batch->results()->where('status', 'failed')->lockForUpdate()->get();
            $count = 0;
            foreach ($failed as $result) {
                $bill = $bills->get($result->billdata_id);
                if (!$bill || $bill->submit || $bill->f_return ||
                    FreightOcrResult::where('billdata_id', $result->billdata_id)->where('id', '>', $result->id)->exists() ||
                    FreightOcrResult::where('billdata_id', $result->billdata_id)->whereIn('status', ['queued', 'processing'])->exists()) {
                    continue;
                }
                $result->update(['status' => 'queued', 'remarks' => null, 'reasons' => null, 'extracted' => null]);
                ProcessFreightOcr::dispatch($result->id)->afterCommit();
                $count++;
            }
            if ($count > 0) {
                $batch->update(['status' => 'processing']);
            }
            return $count;
        });
        return response()->json(['retried' => $retried]);
    }

    public function submitResults(Request $request, FreightAgenticService $agentic)
    {
        $data = $request->validate([
            'batch_id' => 'required|integer|min:1',
            'rows' => 'required|array|min:1|max:1000',
            'rows.*.id' => 'required|integer|min:1|distinct',
            'rows.*.action' => 'required|in:submit,return',
            'rows.*.remark' => 'nullable|string|max:10000',
        ]);
        $userId = (int) auth('admin')->id();
        $batch = FreightOcrBatch::findOrFail($data['batch_id']);

        if ((int) $batch->created_by !== $userId) {
            abort(403);
        }

        $rows = collect($data['rows'])->keyBy(fn ($row) => (int) $row['id']);
        if ($rows->count() !== count($data['rows'])) {
            abort(422, 'Duplicate freight record selected.');
        }

        DB::transaction(function () use ($batch, $rows, $userId, $agentic) {
            // Same lock order as the OCR job: bill first, result second.
            $bills = Billdata::whereIn('id', $rows->keys()->all())
                ->orderBy('id')->lockForUpdate()->get();

            if ($bills->count() !== $rows->count()) {
                abort(422, 'Some selected freight records no longer exist.');
            }
            if ($batch->results()->whereIn('status', ['queued', 'processing'])->exists()) {
                abort(409, 'AI validation is still in progress.');
            }

            foreach ($bills as $bill) {
                if ($bill->submit || $bill->f_return) {
                    abort(422, 'Freight bill is already submitted or returned for LR No. ' . $bill->lr_no);
                }

                $result = FreightOcrResult::where('billdata_id', $bill->id)
                    ->orderByDesc('id')->lockForUpdate()->first();

                if (!$result || (int) $result->batch_id !== (int) $batch->id) {
                    abort(422, 'Please run a new AI validation for LR No. ' . $bill->lr_no);
                }

                $row = $rows->get($bill->id);

                if ($row['action'] === 'submit') {
                    if ($result->status !== 'valid') {
                        abort(422, 'Cannot submit LR No. ' . $bill->lr_no . '. AI validation has not passed.');
                    }

                    try {
                        $agentic->verifySubmission($bill, $result);
                    } catch (QueryException $e) {
                        throw $e;
                    } catch (\RuntimeException $e) {
                        abort(422, $e->getMessage());
                    }

                    $bill->validated_status = 'submitted';
                    $bill->submit = 1;
                    $bill->f_return = 0;
                    $bill->validated_by = $userId;
                    $bill->validated_at = now();
                } else {
                    if (!in_array($result->status, ['valid', 'invalid'], true)) {
                        abort(422, 'Cannot return LR No. ' . $bill->lr_no . '. AI validation is not complete.');
                    }

                    $bill->validated_status = 'returned';
                    $bill->submit = 0;
                    $bill->f_return = 1;
                    $bill->returned_at = now();
                }

                $bill->validation_remark = $row['remark'] ?? $result->remarks ?? '';
                $bill->save();
            }
        });

        return response()->json(['message' => 'Records updated successfully.']);
    }
}
