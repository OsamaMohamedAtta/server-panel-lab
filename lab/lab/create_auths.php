<?php
use App\Models\{Playlist, PlaylistAuth, User};
$p = Playlist::where('name', 'POC')->first(); $u = User::where('name', 'admin')->first();
$spec = [ // key => [max_connections, expires_at]
  'A' => [1, now()->addDays(30)], 'B' => [1, now()->addDays(7)], 'C' => [2, now()->addDays(14)],
  'D' => [1, now()->subDay()],   // already expired
  'E' => [1, now()->addDays(14)], 'L' => [200, now()->addDays(2)],
];
foreach ($spec as $k => [$max, $exp]) {
  $user = getenv("VIEWER_{$k}_USER"); $pass = getenv("VIEWER_{$k}_PASS");
  $a = PlaylistAuth::updateOrCreate(['username' => $user], [
    'name' => "Viewer $k", 'password' => $pass, 'enabled' => true, 'user_id' => $u->id,
    'max_connections' => $max, 'stop_oldest_on_limit' => false, 'expires_at' => $exp]);
  $a->assignTo($p);
  echo "$k id={$a->id} max={$a->max_connections} expires={$a->expires_at}\n";
}
