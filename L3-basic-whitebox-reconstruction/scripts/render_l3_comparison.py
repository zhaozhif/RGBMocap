"""Render Blender Eevee whitebox frames and build synced top/bottom comparison MP4 + contact sheet.

Usage:
  python scripts/render_l3_comparison.py \
    --blend work/l3_scene.blend \
    --source orig.mp4 \
    --out-dir work/render_out \
    --blender D:\Blender\blender.exe \
    --ffmpeg D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\tools\bin\ffmpeg.exe \
    --ffprobe D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\tools\bin\ffprobe.exe
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def run_checked(cmd: list[str], desc: str):
    print(f"[render_l3_comparison] {desc}", flush=True)
    proc = subprocess.run([str(x) for x in cmd], text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"Failed ({proc.returncode}) during {desc}: {cmd}")


def probe_video(ffprobe: Path, source: Path) -> dict:
    raw = subprocess.check_output(
        [
            str(ffprobe),
            "-v",
            "error",
            "-show_streams",
            "-show_format",
            "-of",
            "json",
            str(source),
        ],
        text=True,
        encoding="utf-8",
    )
    data = json.loads(raw)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    has_audio = any(s["codec_type"] == "audio" for s in data["streams"])
    num, den = map(float, v["r_frame_rate"].split("/"))
    fps = num / den if den else 30.0
    return {
        "width": int(v["width"]),
        "height": int(v["height"]),
        "fps": fps,
        "r_frame_rate": v["r_frame_rate"],
        "nb_frames": int(v["nb_frames"]) if v.get("nb_frames", "").isdigit() else 0,
        "duration": float(v.get("duration") or data["format"].get("duration") or 0.0),
        "has_audio": has_audio,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--blend", required=True, type=Path)
    ap.add_argument("--source", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--name", default="output", help="Base filename prefix")
    ap.add_argument("--blender", type=Path, default=Path(r"D:\Blender\blender.exe"))
    ap.add_argument("--ffmpeg", type=Path, default=Path(r"D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\tools\bin\ffmpeg.exe"))
    ap.add_argument("--ffprobe", type=Path, default=Path(r"D:\code\python\huludao\白膜\ExMR\RGBMocap_clone\tools\bin\ffprobe.exe"))
    ap.add_argument("--bitrate", default="26M", help="Target H.264 CBR bitrate (default 26M)")
    ap.add_argument("--samples", type=int, default=16, help="Eevee render samples (default 16)")
    ap.add_argument("--layout", choices=("auto", "vstack", "hstack"), default="auto",
                    help="Comparison layout: auto uses vstack for landscape and hstack for portrait")
    ap.add_argument("--skip-render", action="store_true", help="Reuse existing PNG frames")
    args = ap.parse_args()

    blend = args.blend.resolve(strict=True)
    source = args.source.resolve(strict=True)
    out_dir = args.out_dir.resolve()
    frames_dir = out_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    blender = args.blender if args.blender.is_file() else Path(shutil.which("blender") or "blender")
    ffmpeg = args.ffmpeg if args.ffmpeg.is_file() else Path(shutil.which("ffmpeg") or "ffmpeg")
    ffprobe = args.ffprobe if args.ffprobe.is_file() else Path(shutil.which("ffprobe") or "ffprobe")

    meta = probe_video(ffprobe, source)
    fps_str = meta["r_frame_rate"]

    if not args.skip_render:
        render_expr = (
            "import bpy, sys\n"
            "sc = bpy.context.scene\n"
            "sc.render.engine = 'BLENDER_EEVEE'\n"
            f"sc.eevee.taa_render_samples = {int(args.samples)}\n"
            "sc.render.image_settings.file_format = 'PNG'\n"
            "sc.render.image_settings.color_mode = 'RGB'\n"
            f"sc.render.filepath = r'{frames_dir.as_posix()}/frame_'\n"
            "bpy.ops.render.render(animation=True)\n"
            "print('RENDER_DONE', sc.frame_start, sc.frame_end, sc.render.resolution_x, sc.render.resolution_y)\n"
        )
        run_checked(
            [str(blender), "-b", str(blend), "--python-exit-code", "10", "--python-expr", render_expr],
            desc="Blender Eevee animation render",
        )

    pngs = sorted(frames_dir.glob("frame_*.png"))
    if not pngs:
        raise RuntimeError(f"No rendered PNGs found in {frames_dir}")

    # Probe rendered dimensions from first PNG
    first_probe = json.loads(
        subprocess.check_output(
            [str(ffprobe), "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height", "-of", "json", str(pngs[0])],
            text=True,
            encoding="utf-8",
        )
    )["streams"][0]
    rw, rh = int(first_probe["width"]), int(first_probe["height"])

    whitebox_mp4 = out_dir / f"{args.name}白模.mp4"
    compare_mp4 = out_dir / f"{args.name}_原片对比.mp4"

    # 1. Encode standalone whitebox MP4 (no audio, CFR, high CBR bitrate)
    run_checked(
        [
            str(ffmpeg), "-v", "error", "-y",
            "-framerate", fps_str,
            "-start_number", "1",
            "-i", str(frames_dir / "frame_%04d.png"),
            "-an",
            "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
            "-b:v", args.bitrate, "-minrate", args.bitrate, "-maxrate", args.bitrate,
            "-bufsize", "12M", "-x264-params", "nal-hrd=cbr:force-cfr=1",
            "-r", fps_str, "-fps_mode", "cfr",
            str(whitebox_mp4),
        ],
        desc="encode standalone whitebox MP4",
    )

    # 2. Encode synced comparison MP4 (vstack for landscape, hstack for portrait when layout=auto)
    total_dur = len(pngs) / meta["fps"]
    stack_op = ("hstack" if rh > rw else "vstack") if args.layout == "auto" else args.layout
    vf_stack = (
        f"[0:v]scale={rw}:{rh}:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[top];"
        f"[1:v]scale={rw}:{rh}:flags=lanczos,setsar=1,setpts=PTS-STARTPTS[bot];"
        f"[top][bot]{stack_op}=inputs=2[vout]"
    )
    cmp_cmd = [
        str(ffmpeg), "-v", "error", "-y",
        "-i", str(source),
        "-framerate", fps_str, "-start_number", "1", "-i", str(frames_dir / "frame_%04d.png"),
        "-filter_complex",
        vf_stack + (f";[0:a]apad,atrim=0:{total_dur:.6f}[aout]" if meta["has_audio"] else ""),
        "-map", "[vout]",
    ]
    if meta["has_audio"]:
        cmp_cmd += ["-map", "[aout]", "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "320k"]
    else:
        cmp_cmd += ["-an"]
    cmp_cmd += [
        "-c:v", "libx264", "-preset", "medium", "-pix_fmt", "yuv420p",
        "-b:v", args.bitrate, "-minrate", args.bitrate, "-maxrate", args.bitrate,
        "-bufsize", "12M", "-x264-params", "nal-hrd=cbr:force-cfr=1",
        "-r", fps_str, "-fps_mode", "cfr",
        "-frames:v", str(len(pngs)),
        str(compare_mp4),
    ]
    run_checked(cmp_cmd, desc="encode top/bottom comparison MP4")

    # 3. Generate a 4x4 visual verification contact sheet from the comparison video
    step = max(1, len(pngs) // 16)
    sheet_png = out_dir / "comparison_contact_sheet.png"
    run_checked(
        [
            str(ffmpeg), "-v", "error", "-y",
            "-i", str(compare_mp4),
            "-vf", f"select='not(mod(n,{step}))',scale=480:-1,tile=4x4",
            "-frames:v", "1",
            str(sheet_png),
        ],
        desc="generate comparison contact sheet",
    )

    print(json.dumps({
        "frames_rendered": len(pngs),
        "resolution": [rw, rh],
        "whitebox_mp4": str(whitebox_mp4),
        "compare_mp4": str(compare_mp4),
        "contact_sheet": str(sheet_png),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
