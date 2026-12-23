#!/usr/bin/env python3
"""FFmpeg audio normalization (with optional LUFS / radio FX) and automated WAV QA."""
from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import subprocess
import sys
import wave
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    inspect_wav,
    load_json,
    load_studio_config,
    now_iso,
    read_csv_rows,
    win_no_window_flags,
    write_json,
)


def _locate_audio(folder: Path, audio_id: str) -> Path | None:
    for ext in (".wav", ".WAV", ".flac", ".mp3", ".ogg", ".m4a"):
        p = folder / f"{audio_id}{ext}"
        if p.is_file():
            return p
    return None


def _load_id_filter(only_ids: list[str], ids_file: Path | None) -> set[str]:
    selected = {x.strip() for x in only_ids if x.strip()}
    if ids_file and ids_file.is_file():
        data = load_json(ids_file)
        if isinstance(data, list):
            selected.update(str(x).strip() for x in data if str(x).strip())
        elif isinstance(data, dict):
            for key in ("audio_ids", "bad_ids", "ids"):
                if isinstance(data.get(key), list):
                    selected.update(str(x).strip() for x in data[key] if str(x).strip())
    return selected


def analyze_pcm16_metrics(wav_path: Path) -> dict[str, Any]:
    info = inspect_wav(wav_path)
    with wave.open(str(wav_path), "rb") as audio:
        raw = audio.readframes(audio.getnframes())
    width = info["sample_width_bytes"]
    if not raw or width != 2:
        return {**info, "peak_dbfs": -999.0, "rms_dbfs": -999.0}
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        return {**info, "peak_dbfs": -999.0, "rms_dbfs": -999.0}
    peak = max(abs(min(samples)), abs(max(samples)))
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    peak_dbfs = round(20.0 * math.log10(peak / 32768.0), 2) if peak > 0 else -999.0
    rms_dbfs = round(20.0 * math.log10(rms / 32768.0), 2) if rms > 0 else -999.0
    return {**info, "peak_dbfs": peak_dbfs, "rms_dbfs": rms_dbfs}


def cmd_normalize(
    *,
    cfg: dict[str, Any],
    manifest_csv: Path,
    input_dir: Path,
    output_dir: Path,
    gain_db: float | None,
    loudnorm_lufs: float | None,
    radio_fx: bool,
    only_ids: list[str],
    ids_file: Path | None,
    dry_run: bool,
) -> dict[str, Any]:
    audio_cfg = cfg.get("audio", {})
    ffmpeg = audio_cfg.get("ffmpeg") or shutil.which("ffmpeg")
    if not ffmpeg or not Path(ffmpeg).is_file():
        raise FileNotFoundError(f"FFmpeg not found: {ffmpeg}")

    sr = int(audio_cfg.get("sample_rate", 48000))
    ch = int(audio_cfg.get("channels", 1))
    limiter = float(audio_cfg.get("limiter", 0.95))
    if gain_db is None:
        gain_db = float(audio_cfg.get("gain_db", -12.0))

    _, rows = read_csv_rows(manifest_csv)
    rows = [r for r in rows if (r.get("status") or "ready") in ("ready", "approved")]
    selected = _load_id_filter(only_ids, ids_file)
    if selected:
        rows = [r for r in rows if (r.get("audio_id") or "").strip() in selected]

    output_dir.mkdir(parents=True, exist_ok=True)
    processed = 0
    missing: list[str] = []
    failed: list[dict[str, str]] = []

    for row in rows:
        aid = (row.get("audio_id") or "").strip()
        if not aid:
            continue
        src = _locate_audio(input_dir, aid)
        if src is None:
            missing.append(aid)
            continue
        dst = output_dir / f"{aid}.wav"
        filters: list[str] = []
        if radio_fx:
            # Subtle Helldivers helmet/comms bandpass + compression
            filters.append("highpass=f=280,lowpass=f=3600,acompressor=threshold=-20dB:ratio=3:attack=5:release=60")
        if loudnorm_lufs is not None:
            filters.append(f"loudnorm=I={loudnorm_lufs}:TP=-1.5:LRA=9")
        elif gain_db:
            filters.append(f"volume={gain_db}dB")
        filters.append(f"alimiter=limit={limiter}:level_in=1:level_out=1")

        cmd = [
            str(ffmpeg), "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(src),
            "-map_metadata", "-1",
            "-ac", str(ch),
            "-ar", str(sr),
            "-af", ",".join(filters),
            "-c:a", "pcm_s16le",
            str(dst),
        ]
        if dry_run:
            processed += 1
            continue
        res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, creationflags=win_no_window_flags())
        if res.returncode != 0:
            failed.append({"audio_id": aid, "error": res.stderr.strip()})
        else:
            processed += 1

    return {
        "normalized_at": now_iso(),
        "processed": processed,
        "missing_count": len(missing),
        "missing": missing,
        "failed_count": len(failed),
        "failed": failed,
        "output_dir": str(output_dir.resolve()),
    }


def cmd_inspect(
    *,
    cfg: dict[str, Any],
    manifest_csv: Path,
    audio_dir: Path,
    report_path: Path,
    bad_ids_out: Path | None,
    min_duration_ms: int,
    max_duration_ms: int,
    silence_peak_dbfs: float,
    max_duration_ratio: float,
) -> dict[str, Any]:
    audio_cfg = cfg.get("audio", {})
    expected_sr = int(audio_cfg.get("sample_rate", 48000))
    expected_ch = int(audio_cfg.get("channels", 1))

    _, rows = read_csv_rows(manifest_csv)
    ready = [r for r in rows if (r.get("status") or "ready") in ("ready", "approved")]

    missing: list[str] = []
    unreadable: list[dict[str, str]] = []
    format_errors: list[dict[str, Any]] = []
    bad_items: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    inspected = 0

    for row in ready:
        aid = (row.get("audio_id") or "").strip()
        if not aid:
            continue
        p = audio_dir / f"{aid}.wav"
        if not p.is_file():
            missing.append(aid)
            continue
        try:
            m = analyze_pcm16_metrics(p)
        except Exception as exc:
            unreadable.append({"audio_id": aid, "error": str(exc)})
            continue
        inspected += 1

        if m["sample_rate_hz"] != expected_sr or m["channels"] != expected_ch or m["sample_width_bytes"] != 2:
            format_errors.append(
                {
                    "audio_id": aid,
                    "sample_rate_hz": m["sample_rate_hz"],
                    "channels": m["channels"],
                    "bits": m["bits_per_sample"],
                }
            )

        reasons: list[str] = []
        if m["duration_ms"] < min_duration_ms:
            reasons.append(f"too_short({m['duration_ms']}ms)")
        if m["duration_ms"] > max_duration_ms:
            reasons.append(f"too_long({m['duration_ms']}ms)")
        if m["peak_dbfs"] < silence_peak_dbfs:
            reasons.append(f"silent(peak={m['peak_dbfs']}dBFS)")

        if reasons:
            bad_items.append(
                {
                    "audio_id": aid,
                    "tier": row.get("tier", ""),
                    "text": row.get("text", ""),
                    "duration_ms": m["duration_ms"],
                    "peak_dbfs": m["peak_dbfs"],
                    "rms_dbfs": m["rms_dbfs"],
                    "reasons": reasons,
                }
            )

        orig_str = (row.get("original_duration_ms") or "").strip()
        if orig_str:
            try:
                orig_ms = int(float(orig_str))
                if orig_ms > 0:
                    ratio = m["duration_ms"] / orig_ms
                    delta = abs(m["duration_ms"] - orig_ms)
                    if ratio > max_duration_ratio and delta > 1500:
                        warnings.append(
                            {
                                "audio_id": aid,
                                "kind": "duration_overflow",
                                "actual_ms": m["duration_ms"],
                                "original_ms": orig_ms,
                                "ratio": round(ratio, 2),
                            }
                        )
            except ValueError:
                pass

    expected_ids = {(r.get("audio_id") or "").strip() for r in ready if (r.get("audio_id") or "").strip()}
    actual_ids = {p.stem for p in audio_dir.iterdir() if p.is_file() and p.suffix.lower() == ".wav"}
    extras = sorted(actual_ids - expected_ids)

    bad_ids = sorted(set(missing) | {x["audio_id"] for x in unreadable} | {x["audio_id"] for x in bad_items})
    report = {
        "inspected_at": now_iso(),
        "manifest": str(manifest_csv.resolve()),
        "audio_dir": str(audio_dir.resolve()),
        "expected_count": len(expected_ids),
        "inspected_count": inspected,
        "missing": missing,
        "unreadable": unreadable,
        "format_errors": format_errors,
        "extra_wav_files": extras,
        "bad_count": len(bad_items),
        "bad_items": bad_items,
        "bad_ids": bad_ids,
        "warnings_count": len(warnings),
        "warnings": warnings,
        "pack_ready": not (missing or unreadable or format_errors or extras),
    }
    write_json(report_path, report)
    if bad_ids_out:
        write_json(bad_ids_out, {"generated_at": now_iso(), "count": len(bad_ids), "bad_ids": bad_ids})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_norm = sub.add_parser("normalize", help="Normalize draft WAVs to 48kHz mono 16-bit PCM")
    p_norm.add_argument("--manifest", required=True, type=Path)
    p_norm.add_argument("--input-dir", required=True, type=Path)
    p_norm.add_argument("--output-dir", required=True, type=Path)
    p_norm.add_argument("--gain-db", type=float, default=None)
    p_norm.add_argument("--loudnorm-lufs", type=float, default=None)
    p_norm.add_argument("--radio-fx", action="store_true")
    p_norm.add_argument("--only-id", action="append", default=[])
    p_norm.add_argument("--ids-file", type=Path)
    p_norm.add_argument("--dry-run", action="store_true")

    p_qa = sub.add_parser("inspect", help="Run physical audio QA and emit bad_ids for auto-redraw")
    p_qa.add_argument("--manifest", required=True, type=Path)
    p_qa.add_argument("--audio-dir", required=True, type=Path)
    p_qa.add_argument("--report", required=True, type=Path)
    p_qa.add_argument("--bad-ids-out", type=Path)
    p_qa.add_argument("--min-duration-ms", type=int, default=150)
    p_qa.add_argument("--max-duration-ms", type=int, default=12000)
    p_qa.add_argument("--silence-peak-dbfs", type=float, default=-45.0)
    p_qa.add_argument("--max-duration-ratio", type=float, default=2.5)

    args = parser.parse_args()
    cfg = load_studio_config(args.config)

    if args.cmd == "normalize":
        res = cmd_normalize(
            cfg=cfg,
            manifest_csv=args.manifest,
            input_dir=args.input_dir,
            output_dir=args.output_dir,
            gain_db=args.gain_db,
            loudnorm_lufs=args.loudnorm_lufs,
            radio_fx=args.radio_fx,
            only_ids=args.only_id,
            ids_file=args.ids_file,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1 if (res["missing_count"] or res["failed_count"]) else 0

    if args.cmd == "inspect":
        res = cmd_inspect(
            cfg=cfg,
            manifest_csv=args.manifest,
            audio_dir=args.audio_dir,
            report_path=args.report,
            bad_ids_out=args.bad_ids_out,
            min_duration_ms=args.min_duration_ms,
            max_duration_ms=args.max_duration_ms,
            silence_peak_dbfs=args.silence_peak_dbfs,
            max_duration_ratio=args.max_duration_ratio,
        )
        print(
            json.dumps(
                {
                    "expected_count": res["expected_count"],
                    "inspected_count": res["inspected_count"],
                    "missing_count": len(res["missing"]),
                    "format_errors_count": len(res["format_errors"]),
                    "extra_wav_count": len(res["extra_wav_files"]),
                    "bad_count": res["bad_count"],
                    "warnings_count": res["warnings_count"],
                    "pack_ready": res["pack_ready"],
                    "report": str(args.report.resolve()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0 if res["pack_ready"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
