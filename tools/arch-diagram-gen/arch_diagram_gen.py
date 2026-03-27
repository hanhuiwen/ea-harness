#!/usr/bin/env python3
"""
arch_diagram_gen.py — Architecture YAML → multiple diagram formats

Usage:
    # 最简模式：从 config.yaml 读取 input/output 目录
    python arch_diagram_gen.py -i arch.yaml

    # 指定输出路径（覆盖 config.yaml paths.output_dir）
    python arch_diagram_gen.py -i arch.yaml -o output.drawio
    python arch_diagram_gen.py -i arch.yaml -o output.drawio --png output.png

    # 指定 config 文件（默认自动向上查找 config.yaml）
    python arch_diagram_gen.py -i arch.yaml --config /path/to/config.yaml

    # D2 格式
    python arch_diagram_gen.py -i arch.yaml --d2 output.d2
    d2 --layout=elk output.d2 output.svg

    # PlantUML 格式
    python arch_diagram_gen.py -i arch.yaml --puml output.puml
    plantuml -tsvg output.puml

    # 全格式一次生成
    python arch_diagram_gen.py -i arch.yaml \\
        -o output.drawio --png output.png \\
        --d2 output.d2 --puml output.puml

输入目录（默认）: config.yaml > paths.input_dir  (默认 ./input)
输出目录（默认）: config.yaml > paths.output_dir (默认 ./output)
配置文件:        config.yaml（自动向上查找，或通过 --config 指定）
                 也可通过 ARCH_CONFIG 环境变量指定路径

Requirements:
    pip install pyyaml matplotlib

Exit codes:  0 = success  |  1 = input error  |  2 = write error
"""

import argparse
import os
import sys
from pathlib import Path
import yaml

# 加载共用配置模块（在 tools/ 目录下，arch-diagram-gen/ 的上一级）
_TOOLS_DIR = Path(__file__).parent.parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))
from config_loader import load_config, ArchConfig


# ── PNG helpers (draw.io path) ────────────────────────────────────────────────

def _export_png_via_drawio_cli(drawio_path: str, png_path: str) -> bool:
    import subprocess
    candidates = [
        "drawio",
        "/usr/bin/drawio",
        "/usr/local/bin/drawio",
        "/Applications/draw.io.app/Contents/MacOS/draw.io",
        r"C:\Program Files\draw.io\draw.io.exe",
    ]
    for cmd in candidates:
        try:
            result = subprocess.run(
                [cmd, "--export", "--format", "png", "--output", png_path, drawio_path],
                capture_output=True, timeout=30
            )
            if result.returncode == 0:
                return True
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    return False


def _export_png_via_matplotlib(arch: dict, png_path: str) -> bool:
    try:
        from png_renderer import render_png
        render_png(arch, png_path, dpi=120)
        return True
    except Exception as e:
        import traceback
        print(f"  PNG renderer error: {e}", file=sys.stderr)
        traceback.print_exc()
        return False


# ── Write helper ──────────────────────────────────────────────────────────────

def _write(path: str, content: str, label: str):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"✓ {label} written: {path}")
    except IOError as e:
        print(f"ERROR: Could not write {path}: {e}", file=sys.stderr)
        sys.exit(2)


# ── Main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Convert Architecture YAML to diagram formats"
    )
    parser.add_argument("-i", "--input",  required=True,
                        help="Input YAML file（绝对路径，或相对于当前目录；"
                             "也可放在 config.yaml > paths.input_dir 下直接用文件名）")
    parser.add_argument("-o", "--output", default=None,
                        help="Output .drawio 路径（默认：config.yaml > paths.output_dir/<input_stem>.drawio）")
    parser.add_argument("--png",  default=None,
                        help="PNG 输出路径（默认：output_dir/<input_stem>.png）")
    parser.add_argument("--d2",   default=None,
                        help="D2 输出路径（默认：output_dir/<input_stem>.d2）")
    parser.add_argument("--puml", default=None,
                        help="PlantUML 输出路径（默认：output_dir/<input_stem>.puml）")
    parser.add_argument("--config", default=None,
                        help="config.yaml 路径（默认：自动向上查找，或 ARCH_CONFIG 环境变量）")
    args = parser.parse_args()

    # ── Load ArchHarness config ───────────────────────────────────────────────
    cfg: ArchConfig = load_config(args.config)
    cfg.paths.ensure_dirs()

    input_path = Path(args.input)
    # 如果是相对路径且不存在于 cwd，尝试 input_dir
    if not input_path.is_absolute() and not input_path.exists():
        candidate = cfg.paths.input_path / input_path
        if candidate.exists():
            input_path = candidate

    stem = input_path.stem
    out_dir = cfg.paths.output_path

    # 若未明确指定，默认写入 output_dir
    def _default_out(explicit: str | None, suffix: str) -> str | None:
        if explicit is not None:
            return explicit
        return None  # Only auto-default for drawio; others remain opt-in

    # ── Load YAML ────────────────────────────────────────────────────────────
    if not input_path.exists():
        print(f"ERROR: Input file not found: {input_path}", file=sys.stderr)
        print(f"       Searched: {Path(args.input).resolve()} and {cfg.paths.input_path / args.input}",
              file=sys.stderr)
        sys.exit(1)
    try:
        with open(input_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f)
    except yaml.YAMLError as e:
        print(f"ERROR: Failed to parse YAML: {e}", file=sys.stderr)
        sys.exit(1)

    arch = raw.get("arch", raw) if isinstance(raw, dict) else raw

    # ── Resolve output paths (use config output_dir as default base) ─────────
    drawio_out = args.output or str(out_dir / f"{stem}.drawio")
    png_out    = args.png    or (str(out_dir / f"{stem}.png") if args.png is not None else None)
    d2_out     = args.d2     or None
    puml_out   = args.puml   or None

    # If user passed explicit flags without values (not possible via argparse),
    # fall back to output_dir.  For --d2 / --puml: only write if explicitly requested.
    if args.d2 is not None:
        d2_out = args.d2 or str(out_dir / f"{stem}.d2")
    if args.puml is not None:
        puml_out = args.puml or str(out_dir / f"{stem}.puml")
    if args.png is not None:
        png_out = args.png or str(out_dir / f"{stem}.png")

    print(f"Config: {cfg.raw.get('company', {}).get('name', 'unknown')} | "
          f"output → {out_dir}")
    # ── draw.io (always, unless only --d2 / --puml requested) ────────────────
    if drawio_out or not (d2_out or puml_out):
        from generator import generate_drawio
        try:
            xml_str = generate_drawio(arch)
        except Exception as e:
            import traceback
            print(f"ERROR: draw.io generation failed: {e}", file=sys.stderr)
            traceback.print_exc()
            sys.exit(1)
        _write(drawio_out, xml_str, "draw.io")

        if png_out:
            print(f"  Attempting PNG export → {png_out}")
            if _export_png_via_drawio_cli(drawio_out, png_out):
                print(f"  ✓ PNG via draw.io CLI: {png_out}")
            elif _export_png_via_matplotlib(arch, png_out):
                print(f"  ✓ PNG via matplotlib: {png_out}")
                print("  ⚠  For full-fidelity PNG, install the draw.io desktop CLI.")
            else:
                print("  ✗ PNG export failed. Install drawio CLI or: pip install matplotlib",
                      file=sys.stderr)

    # ── D2 ────────────────────────────────────────────────────────────────────
    if d2_out:
        from d2_generator import generate_d2
        try:
            d2_str = generate_d2(arch)
        except Exception as e:
            import traceback
            print(f"ERROR: D2 generation failed: {e}", file=sys.stderr)
            traceback.print_exc()
            sys.exit(1)
        _write(d2_out, d2_str, "D2")
        print("  Render with: d2 --layout=elk " + d2_out + " output.svg")

    # ── PlantUML ──────────────────────────────────────────────────────────────
    if puml_out:
        from plantuml_generator import generate_plantuml
        try:
            puml_str = generate_plantuml(arch)
        except Exception as e:
            import traceback
            print(f"ERROR: PlantUML generation failed: {e}", file=sys.stderr)
            traceback.print_exc()
            sys.exit(1)
        _write(puml_out, puml_str, "PlantUML")
        print("  Render with: plantuml -tsvg " + puml_out)
        print("  Or paste at: https://www.plantuml.com/plantuml/")
        print("  Or import in draw.io: Extras → Edit Diagram → paste PlantUML")


if __name__ == "__main__":
    main()
