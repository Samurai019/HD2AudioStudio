#!/usr/bin/env python3
"""Headless HD2 WAV -> Wwise WEM -> verified patch/stream -> ZIP MOD packager."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import wave
import zipfile
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    STUDIO_ROOT,
    load_studio_config,
    now_iso,
    read_csv_rows,
    resolve_archive_path,
    resolve_role_archives,
    sha256_bytes,
    timestamp_id,
    win_no_window_flags,
    write_json,
)

VENDOR_DIR = STUDIO_ROOT / "vendor" / "hd2_audio_modder"


def preflight(archive: Path | list[Path], wwise: Path, template: Path) -> tuple[Any, Path, Path]:
    is_single = isinstance(archive, Path)
    archive_list = [archive] if is_single else list(archive)
    if not archive_list:
        raise ValueError("At least one game archive must be provided.")
    resolved_archives = [a.resolve() for a in archive_list]
    wwise, template = wwise.resolve(), template.resolve()
    for a in resolved_archives:
        if not a.is_file():
            raise ValueError(f"Game archive not found: {a}")
        if not re.fullmatch(r"[0-9a-fA-F]{16}", a.name):
            raise ValueError(f"Expected 16-hex original game archive filename, got: {a.name}")
    for label, path in [("WwiseConsole", wwise), ("Wwise template", template)]:
        if not path.is_file():
            raise ValueError(f"{label} not found: {path}")
    if not VENDOR_DIR.is_dir():
        raise ValueError(f"Vendored hd2_audio_modder missing: {VENDOR_DIR}")
    return (resolved_archives[0] if is_single else resolved_archives), wwise, template


def _run_console(command: list[Any], log_path: Path) -> None:
    with log_path.open("w", encoding="utf-8") as log:
        res = subprocess.run(
            [str(x) for x in command],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=win_no_window_flags(),
        )
    if res.returncode != 0:
        raise RuntimeError(f"WwiseConsole failed (exit {res.returncode}); inspect {log_path}")


def build_patch(
    *,
    manifest: Path,
    audio_dir: Path,
    archive: Path | list[Path],
    wwise: Path,
    template: Path,
    output_root: Path,
    report_root: Path,
    patch_name: str = "9ba626afa44a3aa3.patch_0",
    zip_prefix: str = "HD2VoiceMod",
    allow_partial: bool = False,
) -> dict[str, Any]:
    archives_raw, wwise, template = preflight(archive, wwise, template)
    archives = [archives_raw] if isinstance(archives_raw, Path) else list(archives_raw)
    primary_data_dir = archives[0].parent
    manifest = manifest.resolve()
    audio_dir = audio_dir.resolve()
    output_root = output_root.resolve()
    report_root = report_root.resolve()

    for path in (output_root, report_root):
        if path == primary_data_dir or primary_data_dir in path.parents:
            raise ValueError("Output/report directories must NEVER be inside the game data folder.")

    _, rows = read_csv_rows(manifest)
    ready_rows = [r for r in rows if (r.get("status") or "ready") in ("ready", "approved")]
    # Auto-include any additional archives referenced in manifest's archive_id column
    seen_arch = {a.name for a in archives}
    for r in ready_rows:
        aid_col = (r.get("archive_id") or "").strip()
        if aid_col and aid_col not in seen_arch and re.fullmatch(r"[0-9a-fA-F]{16}", aid_col):
            extra_arch = (primary_data_dir / aid_col).resolve()
            if extra_arch.is_file():
                archives.append(extra_arch)
                seen_arch.add(aid_col)
    ids = [(r.get("audio_id") or "").strip() for r in ready_rows]
    if not ids or len(ids) != len(set(ids)) or any(not re.fullmatch(r"\d+", x) for x in ids):
        raise ValueError("Manifest is empty, contains duplicate IDs, or has non-numeric audio_id.")

    actual_wavs = {p.stem for p in audio_dir.iterdir() if p.is_file() and p.suffix.lower() == ".wav"}
    if allow_partial:
        ids = [x for x in ids if x in actual_wavs]
        if not ids:
            raise ValueError("No matching WAV files found in audio_dir for partial pack.")
    elif actual_wavs != set(ids):
        missing = len(set(ids) - actual_wavs)
        extra = len(actual_wavs - set(ids))
        raise ValueError(f"WAV directory mismatch vs manifest: missing={missing}, extra={extra}")

    wav_map = {str((audio_dir / f"{aid}.wav").resolve()): [int(aid)] for aid in ids}
    for wav_path in wav_map:
        with wave.open(wav_path, "rb") as wf:
            if (wf.getframerate(), wf.getnchannels(), wf.getsampwidth()) != (48000, 1, 2) or not wf.getnframes():
                raise ValueError(f"Invalid WAV (must be 48kHz mono 16-bit PCM): {wav_path}")

    stamp = timestamp_id()
    report_dir = report_root / f"patch_{stamp}"
    report_dir.mkdir(parents=True, exist_ok=True)
    output_root.mkdir(parents=True, exist_ok=True)
    stage = output_root / f".incomplete_{stamp}"
    stage.mkdir(parents=True, exist_ok=True)
    published = output_root / stamp

    report: dict[str, Any] = {
        "started_at": now_iso(),
        "status": "running",
        "archive": str(archives[0]),
        "archives": [str(a) for a in archives],
        "manifest": str(manifest),
        "audio_dir": str(audio_dir),
        "patch_name": patch_name,
        "target_count": len(ids),
        "allow_partial": allow_partial,
        "wwise": str(wwise),
    }

    if str(VENDOR_DIR) not in sys.path:
        sys.path.insert(0, str(VENDOR_DIR))

    old_cwd = Path.cwd()
    try:
        os.chdir(report_dir)
        import core
        import env
        import slim
        from backend.db import SQLiteDatabase

        db = SQLiteDatabase(lambda: sqlite3.connect(":memory:"))
        db.cursor.execute("CREATE TABLE sound (wwise_short_id INTEGER)")
        mod = core.Mod("HD2AudioStudio", db)
        env.set_data_path(str(primary_data_dir))
        slim.slim_init(str(primary_data_dir))

        for arch in archives:
            print(f"[packager] Loading game archive: {arch}", flush=True)
            if not mod.load_archive_file(str(arch)):
                raise RuntimeError(f"Failed to load game archive: {arch}")

        targets = {aid: mod.get_audio_source(int(aid)) for aid in ids}
        if len({id(a) for a in targets.values()}) != len(ids):
            raise ValueError("Multiple audio IDs resolved to the same underlying AudioSource.")
        report["original_audio_sha256"] = {aid: sha256_bytes(src.get_data()) for aid, src in targets.items()}

        with tempfile.TemporaryDirectory(prefix="hd2_wwise_") as tmp_str:
            tmp = Path(tmp_str)
            proj_dir = tmp / "template"
            shutil.copytree(
                template.parent,
                proj_dir,
                ignore=shutil.ignore_patterns(".cache", "*.validationcache", "*.prof", "*.wsettings"),
            )
            proj_file = proj_dir / template.name
            core.TMP = str(tmp)
            source_list = mod.create_external_sources_list(list(wav_map))

            print(f"[packager] Wwise encoding {len(ids)} WAVs...", flush=True)
            _run_console([wwise, "migrate", proj_file, "--quiet"], report_dir / "wwise_migrate.log")
            _run_console(
                [wwise, "convert-external-source", proj_file, "--platform", "Windows", "--source-file", source_list, "--output", tmp],
                report_dir / "wwise_convert.log",
            )

            wems = {str(tmp / "Windows" / f"{aid}.wem"): [int(aid)] for aid in ids}
            missing_wems = [p for p in wems if not Path(p).is_file()]
            if missing_wems:
                raise RuntimeError(f"Wwise did not emit {len(missing_wems)} WEM files.")

            expected_hashes = {aid: sha256_bytes((tmp / "Windows" / f"{aid}.wem").read_bytes()) for aid in ids}
            mod.import_wems(wems)
            for aid, src in targets.items():
                if not src.modified or sha256_bytes(src.get_data()) != expected_hashes[aid]:
                    raise RuntimeError(f"Post-import hash verification failed for audio_id={aid}")

        print(f"[packager] Writing patch and re-reading {len(ids)} entries for SHA-256 verification...", flush=True)
        final_dir = stage / "final"
        final_dir.mkdir(parents=True, exist_ok=True)
        mod.write_patch(str(final_dir), patch_name)

        patch_file = final_dir / patch_name
        stream_file = final_dir / f"{patch_name}.stream"
        if not patch_file.is_file() or not stream_file.is_file() or not stream_file.stat().st_size:
            raise RuntimeError("Patch or accompanying .stream file is missing or empty.")

        reread = core.Mod("verification", db)
        if not reread.load_archive_file(str(patch_file)):
            raise RuntimeError("Written patch could not be re-loaded for verification.")
        for aid in ids:
            if sha256_bytes(reread.get_audio_source(int(aid)).get_data()) != expected_hashes[aid]:
                raise RuntimeError(f"Re-read patch mismatch for audio_id={aid}")

        final_files = {
            p.name: {"bytes": p.stat().st_size, "sha256": sha256_bytes(p.read_bytes())}
            for p in (patch_file, stream_file)
        }
        report["final_files"] = final_files

        zip_name = f"{zip_prefix}_{stamp}.zip"
        zip_path = stage / zip_name
        print(f"[packager] Creating & verifying ZIP: {zip_name}", flush=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name in final_files:
                zf.write(final_dir / name, arcname=name)
        with zipfile.ZipFile(zip_path, "r") as zf:
            if zf.namelist() != list(final_files) or zf.testzip() is not None:
                raise RuntimeError("ZIP entry list or CRC integrity check failed.")
            for name, meta in final_files.items():
                if sha256_bytes(zf.read(name)) != meta["sha256"]:
                    raise RuntimeError(f"ZIP content hash mismatch for {name}")

        report["zip_sha256"] = sha256_bytes(zip_path.read_bytes())
        report["verified_count"] = len(ids)
        stage.rename(published)
        report.update(
            status="success",
            finished_at=now_iso(),
            output_dir=str(published / "final"),
            zip=str(published / zip_name),
        )
        print(f"[packager] Done! Verified {len(ids)}/{len(ids)} -> {published / zip_name}", flush=True)
        return report
    except Exception as exc:
        report.update(status="failed", finished_at=now_iso(), error=str(exc), incomplete_output=str(stage))
        raise
    finally:
        os.chdir(old_cwd)
        write_json(report_dir / "build.json", report)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pre = sub.add_parser("preflight", help="Verify game archive, WwiseConsole, and template paths")
    p_pre.add_argument("--role", default=None, help="Target role (helldiver, mission_control, democracy_officer, eagle1, pelican1, buzzard1, ship_master, service_tech)")
    p_pre.add_argument("--slot", default="English1")
    p_pre.add_argument("--archive", type=str)

    p_pkg = sub.add_parser("pack", help="Encode WAVs, build patch/stream, verify SHA-256, and zip")
    p_pkg.add_argument("--manifest", required=True, type=Path)
    p_pkg.add_argument("--audio-dir", required=True, type=Path)
    p_pkg.add_argument("--output-root", required=True, type=Path)
    p_pkg.add_argument("--report-root", required=True, type=Path)
    p_pkg.add_argument("--role", default=None, help="Target role (helldiver, mission_control, democracy_officer, eagle1, pelican1, buzzard1, ship_master, service_tech)")
    p_pkg.add_argument("--slot", default="English1")
    p_pkg.add_argument("--archive", type=str)
    p_pkg.add_argument("--patch-name", type=str, default=None)
    p_pkg.add_argument("--zip-prefix", type=str, default="HD2VoiceMod")
    p_pkg.add_argument("--allow-partial", action="store_true")

    args = parser.parse_args()
    cfg = load_studio_config(args.config)
    wwise = Path(cfg["wwise"]["console_exe"])
    template = Path(cfg["wwise"]["template_wproj"])

    if args.cmd == "preflight":
        archs = resolve_role_archives(cfg, role=args.role, slot=args.slot, archive_override=args.archive)
        a_list, w, t = preflight(archs, wwise, template)
        print(json.dumps({"ok": True, "archives": [str(a) for a in a_list], "wwise": str(w), "template": str(t)}, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "pack":
        archs = resolve_role_archives(cfg, role=args.role, slot=args.slot, archive_override=args.archive)
        patch_name = args.patch_name or cfg["game"].get("default_patch_name", "9ba626afa44a3aa3.patch_0")
        res = build_patch(
            manifest=args.manifest,
            audio_dir=args.audio_dir,
            archive=archs,
            wwise=wwise,
            template=template,
            output_root=args.output_root,
            report_root=args.report_root,
            patch_name=patch_name,
            zip_prefix=args.zip_prefix,
            allow_partial=args.allow_partial,
        )
        print(
            json.dumps(
                {
                    "status": res["status"],
                    "verified_count": res["verified_count"],
                    "zip": res["zip"],
                    "zip_sha256": res["zip_sha256"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
