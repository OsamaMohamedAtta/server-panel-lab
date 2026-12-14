<?php
use Illuminate\Support\Facades\DB;
$a = DB::table('playlist_auths')->where('name', 'Viewer A')->first();
$pw = getenv('VIEWER_A_PASS');
$u = DB::table('users')->where('name', 'admin')->first();
$p = DB::table('playlists')->where('name', 'POC')->first();
echo json_encode([
  'viewer_password_column_equals_plaintext' => $a->password === $pw,
  'viewer_password_column_looks_hashed' => str_starts_with((string)$a->password, '$2y$') || str_starts_with((string)$a->password, '$argon'),
  'admin_password_hash_prefix' => substr($u->password, 0, 7),
  'provider_password_plaintext_in_playlists.xtream_config' => str_contains((string)$p->xtream_config, 'synthetic-test-only'),
  'channel_urls_contain_provider_creds' => DB::table('channels')->where('url', 'like', '%synthetic-test-only%')->count(),
]), "\n";
