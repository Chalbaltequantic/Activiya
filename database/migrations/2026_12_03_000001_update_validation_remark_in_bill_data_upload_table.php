<?php

use Illuminate\Database\Migrations\Migration;
use Illuminate\Support\Facades\DB;

return new class extends Migration
{
    public function up(): void
    {
        DB::statement("ALTER TABLE `bill_data_upload`
            MODIFY COLUMN `validation_remark` TEXT NULL");
    }

    public function down(): void
    {
        // Retain TEXT to prevent loss of existing validation remarks.
    }
};