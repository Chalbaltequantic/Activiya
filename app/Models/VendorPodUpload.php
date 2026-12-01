<?php
namespace App\Models;
use Illuminate\Database\Eloquent\Model;
class VendorPodUpload extends Model
{
    protected $fillable = ['vendor_code','invoice_no','lr_no','lr_no_key','uploaded_by','files','status','progress','error','vendor_pod_id'];
    protected $casts = ['files' => 'array'];
}
