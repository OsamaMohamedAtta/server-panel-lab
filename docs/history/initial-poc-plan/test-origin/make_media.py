"""Generate the synthetic VOD library (runs once at image build)."""

import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from catalog import (EPISODE_MINUTES, MEDIA_DIR, MOVIES, SCALE, SERIES,  # noqa: E402
                     episode_index, episode_path, movie_path)

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def overlay(label):
    # Title + the file's own position (hh:mm:ss.ms) so seeks are visible on screen.
    # Light temporal noise keeps every title near the 1 Mbps target, whatever the pattern.
    return (f"noise=alls=14:allf=t,drawtext=fontfile={FONT}:text='{label}':fontsize=30:fontcolor=white:"
            f"box=1:boxcolor=black@0.6:x=20:y=20,"
            f"drawtext=fontfile={FONT}:text='%{{pts\\:hms}}':fontsize=30:fontcolor=yellow:"
            f"box=1:boxcolor=black@0.6:x=20:y=70")


def encode(src, tone, seconds, label, out_args):
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-f", "lavfi", "-i", f"{src}=size=640x360:rate=25",
           "-f", "lavfi", "-i", f"sine=frequency={tone}:sample_rate=48000",
           "-t", f"{seconds:.2f}", "-vf", overlay(label),
           "-c:v", "libx264", "-preset", "veryfast", "-g", "50",
           "-b:v", "1000k", "-maxrate", "1000k", "-bufsize", "2000k",
           "-c:a", "aac", "-b:a", "96k", *out_args]
    subprocess.run(cmd, check=True)


def poster(name, out):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=0x223355:size=300x450",
                    "-vf", f"drawtext=fontfile={FONT}:text='{name}':fontsize=26:fontcolor=white:"
                           f"x=(w-text_w)/2:y=(h-text_h)/2",
                    "-frames:v", "1", out], check=True)


def main():
    os.makedirs(f"{MEDIA_DIR}/img", exist_ok=True)
    for mid, m in MOVIES.items():
        secs = m["minutes"] * 60 * SCALE
        path = movie_path(mid)
        if m["fmt"] == "mp4":
            encode(m["src"], m["tone"], secs, m["name"], ["-movflags", "+faststart", path])
        elif m["fmt"] == "mkv":
            encode(m["src"], m["tone"], secs, m["name"], [path])
        elif m["fmt"] == "ts":
            encode(m["src"], m["tone"], secs, m["name"], ["-f", "mpegts", path])
        elif m["fmt"] == "m3u8":
            os.makedirs(os.path.dirname(path), exist_ok=True)
            encode(m["src"], m["tone"], secs, m["name"],
                   ["-f", "hls", "-hls_time", "6", "-hls_playlist_type", "vod",
                    "-hls_base_url", f"/hls/{mid}/",
                    "-hls_segment_filename", f"{os.path.dirname(path)}/seg_%03d.ts", path])
        poster(m["name"], f"{MEDIA_DIR}/img/{mid}.png")
        print("made", path, flush=True)

    for sid, s in SERIES.items():
        poster(s["name"], f"{MEDIA_DIR}/img/{sid}.png")
    for eid, (sid, season, num, title) in episode_index().items():
        s = SERIES[sid]
        label = f"{s['name']} S{season:02d}E{num:02d}"
        encode(s["src"], 300 + eid % 100 * 7, EPISODE_MINUTES * 60 * SCALE, label,
               ["-movflags", "+faststart", episode_path(eid)])
        poster(label, f"{MEDIA_DIR}/img/{eid}.png")
        print("made", episode_path(eid), flush=True)


if __name__ == "__main__":
    main()
