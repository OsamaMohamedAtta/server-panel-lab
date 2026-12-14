<?php
$cls = collect(['App\Models\SyncRun', 'App\Models\PlaylistSyncRun'])->first(fn($c) => class_exists($c));
echo $cls, "\n";
foreach ($cls::orderBy('id')->get() as $r) echo json_encode(collect($r->getAttributes())->only(['id','trigger','status','started_at','finished_at','completed_at','created_at'])), "\n";
