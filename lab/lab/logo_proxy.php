<?php
$p = App\Models\Playlist::where('name', 'POC')->first(); $p->update(['enable_logo_proxy' => true]);
echo "enable_logo_proxy=", var_export($p->fresh()->enable_logo_proxy, true), "\n";
