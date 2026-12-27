"""Compatibility entry point for the two-engine GitHub Actions workflow."""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(__file__).resolve().parent
RENDERER = SRC / "cinematic.py"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=("tech", "mystery"), required=True)
    parser.add_argument("--format", choices=("short", "long"), default="short")
    args = parser.parse_args()

    if not RENDERER.is_file():
        raise SystemExit(
            "Missing src/cinematic.py. Put cinematic.py beside engine.py."
        )

    subprocess.run(
        [sys.executable, str(RENDERER),
         "--format", args.format, "--style", args.engine],
        cwd=ROOT,
        check=True,
    )

    output_dir = ROOT / "output"
    artifact_dir = ROOT / "out"
    artifact_dir.mkdir(exist_ok=True)
    prefix = f"{args.engine}_{args.format}"

    for suffix in (".mp4", ".srt", "_credits.json"):
        source = output_dir / f"{prefix}{suffix}"
        if source.is_file():
            shutil.copy2(source, artifact_dir / source.name)

    (artifact_dir / f"{prefix}_render-info.txt").write_text(
        f"engine={args.engine}\nformat={args.format}\n"
        "renderer=src/cinematic.py\n",
        encoding="utf-8",
    )

    if not (artifact_dir / f"{prefix}.mp4").is_file():
        raise SystemExit(f"Expected output/{prefix}.mp4 was not created.")

    print(f"SUCCESS: out/{prefix}.mp4")


if __name__ == "__main__":
    main()
