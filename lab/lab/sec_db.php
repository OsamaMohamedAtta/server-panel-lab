<?php
$u=DB::table('users')->get(['name','must_change_password','password']);
foreach($u as $r) echo "user {$r->name} must_change=".var_export($r->must_change_password,true)." bcrypt=".(str_starts_with($r->password,'$2y$')?'yes':'no')."\n";
foreach(DB::table('playlist_auths')->orderBy('id')->get(['id','username','password']) as $r) echo "auth {$r->id} {$r->username} hashed=".(Illuminate\Support\Facades\Hash::isHashed($r->password)?'yes':'NO')." prefix=".substr($r->password,0,7)."\n";
foreach(DB::table('playlists')->get(['id','xtream_config']) as $r){ $c=json_decode($r->xtream_config,true); echo "playlist {$r->id} url=".($c['url']??'')." user_raw=".substr($c['username']??'',0,12)." pass_raw=".substr($c['password']??'',0,12)."\n"; }
$p=App\Models\Playlist::find(1); echo "model decrypt: user=".$p->xtream_config['username']." pass_ok=".var_export($p->xtream_config['password']==='synthetic-test-only',true)."\n";
echo "channel urls with provider password: ".DB::table('channels')->where('url','like','%synthetic-test-only%')->count()."\n";
