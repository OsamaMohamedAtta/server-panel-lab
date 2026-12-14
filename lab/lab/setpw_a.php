<?php
$a = App\Models\PlaylistAuth::where('name', 'Viewer A')->first();
$a->update(['password' => getenv('NEWPW')]);
echo json_encode(['changed_at' => microtime(true), 'stored_is_hash' => Illuminate\Support\Facades\Hash::isHashed($a->getRawOriginal('password'))]), "\n";
