<?php
// Lab build step: the upstream image ships an authoritative Composer classmap and no
// composer binary, so classes added by the patches are registered here.
$classes = [
    'App\\Casts\\EncryptedXtreamConfig' => '/app/Casts/EncryptedXtreamConfig.php',
    'App\\Http\\Middleware\\EnsurePasswordChanged' => '/app/Http/Middleware/EnsurePasswordChanged.php',
    'App\\Services\\PlaybackSessionService' => '/app/Services/PlaybackSessionService.php',
];
$dir = '/var/www/html/vendor/composer/';
$static = file_get_contents($dir.'autoload_static.php');
$map = file_get_contents($dir.'autoload_classmap.php');
foreach ($classes as $class => $path) {
    $key = var_export($class, true);
    if (! str_contains($static, $key.' =>')) {
        $static = preg_replace('/(public static \$classMap = array \(\n)/', "$1        $key => __DIR__ . '/../..' . '$path',\n", $static, 1);
        $map = preg_replace('/(return array\(\n)/', "$1    $key => \$baseDir . '$path',\n", $map, 1);
    }
}
file_put_contents($dir.'autoload_static.php', $static);
file_put_contents($dir.'autoload_classmap.php', $map);
