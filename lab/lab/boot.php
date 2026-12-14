<?php
// Lab helper: boots the editor's own Laravel app (no project files are changed) and runs a snippet.
chdir('/var/www/html');
require '/var/www/html/vendor/autoload.php';
$app = require '/var/www/html/bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
$snippet = $argv[1] ?? '';
require $snippet;
