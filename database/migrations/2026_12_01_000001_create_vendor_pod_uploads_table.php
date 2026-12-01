<?php
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;
use Illuminate\Support\Facades\Schema;
return new class extends Migration {
    public function up(): void
    {
        Schema::create('vendor_pod_uploads', function (Blueprint $table) {
            $table->id();
            $table->string('vendor_code', 50)->index();
            $table->string('invoice_no', 100);
            $table->string('lr_no', 100);
            $table->string('lr_no_key', 100)->nullable()->unique();
            $table->unsignedBigInteger('uploaded_by');
            $table->json('files');
            $table->string('status', 20)->default('pending')->index();
            $table->unsignedTinyInteger('progress')->default(0);
            $table->text('error')->nullable();
            $table->unsignedBigInteger('vendor_pod_id')->nullable();
            $table->timestamps();
        });
    }
    public function down(): void { Schema::dropIfExists('vendor_pod_uploads'); }
};
