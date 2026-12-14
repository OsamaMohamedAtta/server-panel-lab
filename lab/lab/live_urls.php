<?php
use App\Models\{Playlist, Channel};
$p = Playlist::where('name', 'POC')->first();
echo json_encode(Channel::where('playlist_id', $p->id)->where('is_vod', false)->orderBy('id')->get()
  ->map(fn($c) => "$c->id:" . preg_replace('#/live/[^/]+/[^/]+/#', '/live/<u>/<p>/', parse_url($c->url, PHP_URL_PATH)))->all()), "\n";
