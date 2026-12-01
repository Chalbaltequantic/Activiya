<?php

namespace App\Services;

use Illuminate\Http\UploadedFile;
use Illuminate\Support\Facades\Storage;
use Illuminate\Support\Str;

class PodImageCompressionService
{
    public const MAX_BYTES = 2097152;
    public const MAX_INPUT_KB = 10240;

    public function store(UploadedFile $file, string $folder): string
    {
        $mime = $file->getMimeType();
        $formats = ['image/jpeg' => 'jpg', 'image/png' => 'png', 'image/webp' => 'webp', 'application/pdf' => 'pdf'];
        if (!$file->isValid() || !isset($formats[$mime]) || $file->getSize() > self::MAX_INPUT_KB * 1024) {
            throw new \DomainException('Invalid document or incoming file exceeds 10 MB.');
        }
        $directory = 'vendor-pods/' . $folder;
        if ($mime === 'application/pdf') {
            if ($file->getSize() > self::MAX_BYTES) {
                throw new \DomainException('PDF exceeds 2 MB. Please upload a smaller PDF.');
            }
            return $this->storeOriginal($file, $directory, 'pdf');
        }
        $info = @getimagesize($file->getPathname());
        if (!$info || ($info['mime'] ?? '') !== $mime || $info[0] > 10000 || $info[1] > 10000 || $info[0] * $info[1] > 25000000) {
            throw new \DomainException('Invalid image or image exceeds the 25 megapixel processing limit.');
        }
        if ($file->getSize() <= self::MAX_BYTES) {
            return $this->storeOriginal($file, $directory, $formats[$mime]);
        }
        if (!extension_loaded('gd')) {
            throw new \DomainException('Image compression is unavailable. Please contact the administrator.');
        }
        $decoder = ['image/jpeg' => 'imagecreatefromjpeg', 'image/png' => 'imagecreatefrompng', 'image/webp' => 'imagecreatefromwebp'][$mime];
        $source = function_exists($decoder) ? @$decoder($file->getPathname()) : false;
        if (!$source) {
            throw new \DomainException('Unable to decode the image.');
        }
        try {
            // Preserve common JPEG camera orientation when EXIF is available.
            if ($mime === 'image/jpeg' && function_exists('exif_read_data')) {
                $exif = @exif_read_data($file->getPathname());
                $orientation = (int) ($exif['Orientation'] ?? 1);
                if (in_array($orientation, [2, 4, 5, 7], true)) {
                    imageflip($source, IMG_FLIP_HORIZONTAL);
                }
                $angle = [3 => 180, 4 => 180, 5 => 90, 6 => -90, 7 => -90, 8 => 90][$orientation] ?? 0;
                if ($angle) {
                    $rotated = imagerotate($source, $angle, 0);
                    if (!$rotated) throw new \DomainException('Unable to orient the photo.');
                    imagedestroy($source);
                    $source = $rotated;
                }
            }
            $width = imagesx($source);
            $height = imagesy($source);
            $longest = max($width, $height);
            foreach ([min(3200, $longest), min(2600, $longest), min(2000, $longest), min(1600, $longest)] as $dimension) {
                $scale = $dimension / $longest;
                $w = max(1, (int) round($width * $scale));
                $h = max(1, (int) round($height * $scale));
                $canvas = imagecreatetruecolor($w, $h);
                if (!$canvas) throw new \DomainException('Unable to allocate image canvas.');
                try {
                    imagefill($canvas, 0, 0, imagecolorallocate($canvas, 255, 255, 255));
                    imagecopyresampled($canvas, $source, 0, 0, 0, 0, $w, $h, $width, $height);
                    foreach ([92, 85, 78, 70] as $quality) {
                        ob_start();
                        try {
                            $ok = imagejpeg($canvas, null, $quality);
                            $bytes = ob_get_contents();
                        } finally {
                            ob_end_clean();
                        }
                        if ($ok && $bytes && strlen($bytes) <= self::MAX_BYTES) {
                            $path = $directory . '/' . Str::uuid() . '.jpg';
                            if (!Storage::disk('vendor_pods')->put($path, $bytes)) {
                                throw new \RuntimeException('Document storage failed.');
                            }
                            return $path;
                        }
                    }
                } finally {
                    imagedestroy($canvas);
                }
            }
        } finally {
            imagedestroy($source);
        }
        throw new \DomainException('Image could not be compressed to 2 MB. Please upload a smaller image.');
    }

    private function storeOriginal(UploadedFile $file, string $directory, string $extension): string
    {
        $path = $file->storeAs($directory, Str::uuid() . '.' . $extension, 'vendor_pods');
        if (!$path) throw new \RuntimeException('Document storage failed.');
        return $path;
    }
}
