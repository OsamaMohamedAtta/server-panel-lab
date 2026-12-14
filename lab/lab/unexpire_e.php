<?php
$a = App\Models\PlaylistAuth::where('name', 'Viewer E')->first(); $a->update(['expires_at' => now()->addDays(14)]);
echo "E expires_at=", $a->expires_at, "\n";
