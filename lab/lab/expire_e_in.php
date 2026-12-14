<?php
$a = App\Models\PlaylistAuth::where('name', 'Viewer E')->first();
$a->update(['expires_at' => now()->addSeconds((int) getenv('SECS'))]);
echo json_encode(['set_at' => microtime(true), 'expires_at' => $a->expires_at->getTimestamp()]), "\n";
