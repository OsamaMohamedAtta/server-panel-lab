<?php
use App\Models\Playlist; use App\Jobs\ProcessM3uImport; use App\Services\SyncPipelineService;
// Same call path as the editor's "Sync" action / API refresh (PlaylistController::refreshPlaylist)
$p = Playlist::where('name', 'POC')->first();
$run = app(SyncPipelineService::class)->startImport($p, trigger: 'api_refresh');
dispatch(new ProcessM3uImport($p, true, syncRunId: $run->id));
echo "dispatched\n";
