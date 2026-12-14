<?php
$a = App\Models\PlaylistAuth::where('name', 'Viewer C')->first();
$a->update(['enabled' => (bool) (int) getenv('EN')]);
echo json_encode(['at' => microtime(true), 'enabled' => $a->enabled]), "\n";
