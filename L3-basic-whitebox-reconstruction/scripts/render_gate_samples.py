"""Render exact source frame0 samples from the final .blend for release verification."""

import argparse
import json
import sys
from pathlib import Path

import bpy


def main():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--frames", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(raw)
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    frames = json.loads(args.frames.read_text(encoding="utf-8-sig"))
    args.out.mkdir(parents=True, exist_ok=True)
    for frame0 in frames:
        match = next((shot for shot in config["shots"]
                      if shot["start_frame0"] <= frame0 < shot["end_frame0"]), None)
        if match is None:
            raise ValueError(f"no shot covers frame0 {frame0}")
        scene = bpy.data.scenes[match["scene"]]
        if scene.render.engine not in {"BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"}:
            raise ValueError(
                f"scene {scene.name!r} uses {scene.render.engine}; "
                "save it with Blender Eevee and render the matching video before verifying samples"
            )
        scene.frame_set(frame0 + match.get("blender_frame_offset", 1))
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(args.out / f"frame_{frame0:06d}.png")
        bpy.ops.render.render(scene=scene.name, write_still=True)
        if not Path(scene.render.filepath).is_file():
            raise RuntimeError(f"render output missing: frame0 {frame0}")
        print("GATE_RENDER_SAMPLE", frame0, scene.name, scene.render.engine, flush=True)


if __name__ == "__main__":
    main()
