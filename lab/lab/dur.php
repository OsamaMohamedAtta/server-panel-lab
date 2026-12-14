<?php
$c=App\Models\Channel::find(4); echo json_encode(['info'=>$c->info]),"\n";
$e=App\Models\Episode::find(1); echo json_encode(['info'=>$e->info]),"\n";
