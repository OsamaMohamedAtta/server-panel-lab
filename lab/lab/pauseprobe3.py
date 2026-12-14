import os, sys
src = open("/lab/pauseprobe2.py").read().replace('"pause_s": 90', '"pause_s": 90, "CLIENT_TIMEOUT": "default 10"')
exec(src)
