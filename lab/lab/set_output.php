<?php
use App\Models\{Playlist, Channel}; use App\Jobs\ProcessM3uImport; use App\Services\SyncPipelineService;
$fmt = getenv('OUT_FMT') ?: 'ts';
$p = Playlist::where('name', 'POC')->first();
$cfg = $p->xtream_config; $cfg['output'] = $fmt; $p->update(['xtream_config' => $cfg]);
$run = app(SyncPipelineService::class)->startImport($p, trigger: 'api_refresh');
dispatch(new ProcessM3uImport($p, true, syncRunId: $run->id));
echo "output=$fmt sync dispatched run={$run->id}\n";
