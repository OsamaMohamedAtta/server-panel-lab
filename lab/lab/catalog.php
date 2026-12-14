<?php
use App\Models\{Playlist, Channel, Group, Series, Season, Episode, Category, Epg, EpgChannel};
$p = Playlist::where('name', 'POC')->first();
$ch = Channel::where('playlist_id', $p->id);
$out = [
  'playlist_status' => (string)($p->status?->value ?? $p->status), 'synced' => (string)$p->synced, 'errors' => $p->errors,
  'live_channels' => (clone $ch)->where('is_vod', false)->count(),
  'live_enabled' => (clone $ch)->where('is_vod', false)->where('enabled', true)->count(),
  'vod_channels' => (clone $ch)->where('is_vod', true)->count(),
  'groups' => Group::where('playlist_id', $p->id)->get(['name', 'type'])->map(fn($g) => $g->name . '/' . $g->type)->all(),
  'series_categories' => Category::where('playlist_id', $p->id)->pluck('name')->all(),
  'series' => Series::where('playlist_id', $p->id)->get(['id', 'name', 'enabled', 'source_series_id'])->toArray(),
  'seasons' => Season::where('playlist_id', $p->id)->count(),
  'episodes' => Episode::where('playlist_id', $p->id)->count(),
  'vod_with_plot' => (clone $ch)->where('is_vod', true)->get()->filter(fn($c) => !empty(data_get($c->info, 'plot')))->count(),
  'vod_ext' => (clone $ch)->where('is_vod', true)->pluck('container_extension', 'source_id')->all(),
  'epgs' => Epg::get(['id', 'name', 'status', 'url'])->map(fn($e) => [$e->id, $e->name, (string)($e->status?->value ?? $e->status), preg_replace('/password=[^&]+/', 'password=***', $e->url)])->all(),
  'epg_channels' => EpgChannel::count(),
  'live_with_epg_map' => (clone $ch)->where('is_vod', false)->whereNotNull('epg_channel_id')->count(),
  'dup_source_ids' => (clone $ch)->select('source_id')->groupBy('source_id', 'is_vod')->havingRaw('count(*) > 1')->get()->count(),
];
echo json_encode($out, JSON_PRETTY_PRINT), "\n";
