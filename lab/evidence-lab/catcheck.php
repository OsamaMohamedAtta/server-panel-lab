<?php
use Illuminate\Support\Facades\DB;
$p = DB::table('playlists')->where('name', 'POC')->first();
$dup = fn($t, $col) => DB::table($t)->where('playlist_id', $p->id)->select($col)->groupBy($col)->havingRaw('count(*) > 1')->count();
echo json_encode([
  'sync_runs' => DB::table('sync_runs')->where('playlist_id', $p->id)->count(),
  'live_channels' => DB::table('channels')->where('playlist_id', $p->id)->where('is_vod', false)->count(),
  'vod_channels' => DB::table('channels')->where('playlist_id', $p->id)->where('is_vod', true)->count(),
  'series' => DB::table('series')->where('playlist_id', $p->id)->count(),
  'episodes' => DB::table('episodes')->where('playlist_id', $p->id)->count(),
  'duplicate_channel_source_ids' => $dup('channels', 'source_id'),
  'duplicate_episode_source_ids' => $dup('episodes', 'source_episode_id'),
  'channel_ids' => DB::table('channels')->where('playlist_id', $p->id)->orderBy('id')->pluck('id'),
]), "\n";
