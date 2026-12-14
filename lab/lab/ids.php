<?php
echo json_encode(['channels' => App\Models\Channel::orderBy('id')->pluck('id'), 'episodes' => App\Models\Episode::orderBy('id')->pluck('id'),
  'series' => App\Models\Series::orderBy('id')->pluck('id'), 'channel_count' => App\Models\Channel::count(), 'episode_count' => App\Models\Episode::count()]), "\n";
