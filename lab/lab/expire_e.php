<?php
$a = App\Models\PlaylistAuth::where('name', 'Viewer E')->first();
$a->update(['expires_at' => now()->subSecond()]);
echo date('H:i:s'), " Viewer E expires_at set to ", $a->expires_at, "\n";
