<?php
use App\Models\Playlist; use App\Models\User;
$u = User::where('name', 'admin')->first();
if (Playlist::where('name', 'POC')->exists()) { echo "exists\n"; return; }
$p = Playlist::create([
  'name' => 'POC', 'user_id' => $u->id,
  'xtream' => true,
  'xtream_config' => ['url' => 'http://test-origin:8080', 'username' => 'poc', 'password' => 'synthetic-test-only',
                      'output' => 'ts', 'import_options' => ['live', 'vod', 'series'], 'import_epg' => true],
  'enable_proxy' => true,
  'enable_channels' => true, 'enable_vod_channels' => true, 'enable_series' => true,
  'auto_fetch_series_metadata' => true, 'auto_fetch_vod_metadata' => true,
]);
echo json_encode(['id' => $p->id, 'uuid' => $p->uuid]), "\n";
