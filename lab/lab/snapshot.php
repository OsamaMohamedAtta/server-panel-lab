<?php
use App\Models\{Playlist, Channel, Series, Season, Episode, EpgChannel};
$p = Playlist::where('name', 'POC')->first();
$snap = [
  'channels' => Channel::where('playlist_id', $p->id)->orderBy('id')->get(['id', 'source_id', 'is_vod', 'title', 'enabled'])->map(fn($c) => "$c->id:$c->source_id:" . (int)$c->is_vod . ":" . (int)$c->enabled)->all(),
  'series' => Series::where('playlist_id', $p->id)->orderBy('id')->get()->map(fn($s) => "$s->id:$s->source_series_id")->all(),
  'seasons' => Season::where('playlist_id', $p->id)->orderBy('id')->get()->map(fn($s) => "$s->id:$s->series_id:S$s->season_number")->all(),
  'episodes' => Episode::where('playlist_id', $p->id)->orderBy('id')->get()->map(fn($e) => "$e->id:$e->source_episode_id:S{$e->season}E{$e->episode_num}")->all(),
  'epg_channels' => EpgChannel::count(),
  'synced' => (string)$p->synced, 'status' => (string)($p->status?->value ?? $p->status),
];
echo json_encode($snap), "\n";
