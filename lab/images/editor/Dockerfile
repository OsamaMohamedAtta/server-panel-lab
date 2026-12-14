# Lab-only image: the pinned upstream m3u-editor 0.14.9 with the patched files copied over.
FROM sparkison/m3u-editor:0.14.9@sha256:4fb35fa6cd2f4d5c76370c455980ecc0a1c187238676fc0ec036e146312716f9
COPY --chown=m3ue:m3ue overlay/ /var/www/html/
COPY laravel.tmpl /etc/nginx/conf.d/laravel.tmpl
COPY xtream.tmpl /etc/nginx/conf.d/xtream.tmpl
COPY register-classes.php /tmp/register-classes.php
RUN php /tmp/register-classes.php && rm /tmp/register-classes.php \
 && php -r 'require "/var/www/html/vendor/autoload.php"; foreach (["App\\Casts\\EncryptedXtreamConfig","App\\Http\\Middleware\\EnsurePasswordChanged","App\\Services\\PlaybackSessionService"] as $c) { if (!class_exists($c)) { fwrite(STDERR, "missing $c\n"); exit(1);} } echo "classes ok\n";'
