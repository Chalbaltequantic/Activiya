<?php
namespace App\Jobs;
use App\Models\VendorPod;
use App\Models\VendorPodUpload;
use App\Services\PodImageCompressionService;
use Illuminate\Bus\Queueable;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Bus\Dispatchable;
use Illuminate\Queue\InteractsWithQueue;
use Illuminate\Queue\SerializesModels;
use Illuminate\Queue\Middleware\WithoutOverlapping;
use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Storage;
class ProcessVendorPodJob implements ShouldQueue
{
    use Dispatchable, InteractsWithQueue, Queueable, SerializesModels;
    public $tries = 3;
    public $timeout = 240;
    public $backoff = 30;
	
    public function __construct(public int $uploadId) {
		
		$this->onConnection('vendor_pod');
		$this->onQueue('vendor-pod');
	}
	
	
    public function middleware(): array
    {
        return [(new WithoutOverlapping('vendor-pod-'.$this->uploadId))->releaseAfter(30)->expireAfter(300)];
    }
    public function handle(PodImageCompressionService $compression): void
    {
        $upload = VendorPodUpload::findOrFail($this->uploadId);
        if (in_array($upload->status, ['completed','failed'], true)) return;
        $upload->update(['status'=>'processing','progress'=>0,'error'=>null]);
        $paths = [];
        try {
            $total = count($upload->files);
            foreach ($upload->files as $field => $path) {
                $absolute = Storage::disk('local')->path($path);
                if (!is_file($absolute)) throw new \DomainException('Temporary document is missing. Please upload again.');
                $file = new UploadedFile($absolute, basename($path), null, UPLOAD_ERR_OK, true);
                $folder = ['pod_front'=>'front','pod_back'=>'back','other_document'=>'other'][$field];
                $paths[$field.'_path'] = $compression->store($file, $folder);
                $upload->update(['progress'=>(int) floor(count($paths)*90/$total)]);
            }
            DB::transaction(function () use ($upload, $paths) {
                $current = VendorPodUpload::lockForUpdate()->findOrFail($upload->id);
                if ($current->status !== 'processing') throw new \RuntimeException('Upload is no longer processing.');
                if (VendorPod::withTrashed()->where('lr_no_key',$current->lr_no_key)->exists()) throw new \DomainException('LR/CN number already uploaded.');
                $pod = VendorPod::create(array_merge(['vendor_code'=>$current->vendor_code,'invoice_no'=>$current->invoice_no,'lr_no'=>$current->lr_no,'lr_no_key'=>$current->lr_no_key,'uploaded_by'=>$current->uploaded_by], $paths));
                $current->update(['status'=>'completed','progress'=>100,'vendor_pod_id'=>$pod->id,'lr_no_key'=>null]);
            });
        } catch (\Throwable $e) {
            foreach ($paths as $path) Storage::disk('vendor_pods')->delete($path);
            if ($e instanceof \DomainException) { $this->failed($e); return; }
            throw $e;
        }
        $this->cleanup($upload);
    }
    public function failed(\Throwable $e): void
    {
        $upload = VendorPodUpload::find($this->uploadId);
        if (!$upload || $upload->status === 'completed') return;
        $upload->update(['status'=>'failed','error'=>$e instanceof \DomainException ? $e->getMessage() : 'Processing failed. Please upload again or contact administrator.','lr_no_key'=>null]);
        $this->cleanup($upload);
    }
    private function cleanup(VendorPodUpload $upload): void
    {
        try { Storage::disk('local')->delete(array_values($upload->files)); } catch (\Throwable $e) { report($e); }
    }
}
