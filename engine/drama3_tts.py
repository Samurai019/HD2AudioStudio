#!/usr/bin/env python3
"""Batch & single-line TTS generator for F:\\audio.cpp (Fish Audio Drama 3)."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import random
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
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


def check_health(base_url: str, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/health", timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            return resp.status == 200, body
    except Exception as exc:
        return False, str(exc)


def ensure_server(cfg: dict[str, Any], wait_seconds: float = 60.0) -> dict[str, Any]:
    d3 = cfg["drama3"]
    base_url = d3["server_url"].rstrip("/")
    ok, body = check_health(base_url)
    if ok:
        return {"started": False, "url": base_url, "health": body}

    server_exe = Path(d3["server_exe"])
    server_cfg = Path(d3["server_config"])
    if not server_exe.is_file() or not server_cfg.is_file():
        raise FileNotFoundError(f"Drama 3 server binary or config missing: {server_exe}, {server_cfg}")

    subprocess.Popen(
        [str(server_exe), "--config", str(server_cfg)],
        cwd=str(server_exe.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=win_no_window_flags(),
    )
    deadline = time.monotonic() + wait_seconds
    last_err = ""
    while time.monotonic() < deadline:
        ok, body = check_health(base_url, timeout=2.0)
        if ok:
            return {"started": True, "url": base_url, "health": body}
        last_err = body
        time.sleep(1.0)
    raise RuntimeError(f"Drama 3 server failed to become healthy within {wait_seconds}s: {last_err}")


def prepare_reference_wav(ref_path: Path, ffmpeg: str | None, work_dir: Path) -> Path:
    """Convert non-WAV reference audio (e.g. mp3/flac/ogg) to 48kHz mono PCM WAV."""
    ref_path = ref_path.resolve()
    if not ref_path.is_file():
        raise FileNotFoundError(f"Reference audio not found: {ref_path}")
    if ref_path.suffix.lower() == ".wav":
        try:
            inspect_wav(ref_path)
            return ref_path
        except Exception:
            pass
    if not ffmpeg or not Path(ffmpeg).is_file():
        raise RuntimeError(f"Reference audio {ref_path.name} is not PCM WAV and ffmpeg is not available.")
    work_dir.mkdir(parents=True, exist_ok=True)
    out_wav = work_dir / f"{ref_path.stem}_ref.wav"
    cmd = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(ref_path),
        "-ac", "1", "-ar", "48000", "-c:a", "pcm_s16le",
        str(out_wav),
    ]
    res = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, creationflags=win_no_window_flags())
    if res.returncode != 0 or not out_wav.is_file():
        raise RuntimeError(f"Failed to convert reference audio to WAV: {res.stderr}")
    return out_wav


def synthesize_one_http(
    *,
    base_url: str,
    model_id: str,
    text: str,
    ref_wav: Path,
    ref_text: str,
    options: dict[str, Any],
    timeout: int = 300,
) -> bytes:
    """Call audio.cpp server /v1/audio/speech (with automatic fallback to /v1/tasks/run)."""
    url_speech = base_url.rstrip("/") + "/v1/audio/speech"
    req_options = dict(options)
    if ref_text:
        req_options["reference_text"] = ref_text

    payload = {
        "model": model_id,
        "input": text,
        "response_format": "wav",
        "voice_ref": str(ref_wav.resolve()),
        "options": req_options,
    }
    req = urllib.request.Request(
        url_speech,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "audio/wav, application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read()
            if "application/json" in ctype:
                data = json.loads(raw.decode("utf-8", "replace"))
                if "audio" in data:
                    return base64.b64decode(data["audio"])
                raise RuntimeError(f"Unexpected JSON response from /v1/audio/speech: {data!r}")
            return raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        # Fallback: if server rejects voice_ref path on /v1/audio/speech, try /v1/tasks/run
        if exc.code in (400, 404, 422):
            return _synthesize_via_tasks_run(
                base_url=base_url,
                model_id=model_id,
                text=text,
                ref_wav=ref_wav,
                ref_text=ref_text,
                options=req_options,
                timeout=timeout,
                first_error=f"HTTP {exc.code}: {body}",
            )
        raise RuntimeError(f"HTTP {exc.code} from /v1/audio/speech: {body}") from exc


def _synthesize_via_tasks_run(
    *,
    base_url: str,
    model_id: str,
    text: str,
    ref_wav: Path,
    ref_text: str,
    options: dict[str, Any],
    timeout: int,
    first_error: str,
) -> bytes:
    url_task = base_url.rstrip("/") + "/v1/tasks/run"
    payload = {
        "model": model_id,
        "task": "tts",
        "input": {
            "text": text,
            "voice_ref": str(ref_wav.resolve()),
            "reference_text": ref_text,
        },
        "options": options,
        "response_format": "wav",
    }
    req = urllib.request.Request(
        url_task,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "audio/wav, application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = resp.headers.get("Content-Type", "")
            raw = resp.read()
            if "application/json" in ctype:
                data = json.loads(raw.decode("utf-8", "replace"))
                audio_b64 = data.get("audio") or (data.get("output") or {}).get("audio")
                if audio_b64:
                    return base64.b64decode(audio_b64)
                raise RuntimeError(f"No audio in /v1/tasks/run response: {data!r}")
            return raw
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"/v1/audio/speech failed ({first_error}); /v1/tasks/run failed (HTTP {exc.code}: {body})") from exc


def load_id_filter(only_ids: list[str], ids_file: Path | None) -> set[str]:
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


def run_batch(
    *,
    cfg: dict[str, Any],
    manifest_csv: Path,
    reference_audio: Path,
    reference_text: str,
    output_dir: Path,
    report_path: Path,
    only_ids: list[str],
    ids_file: Path | None,
    limit: int,
    overwrite: bool,
    seed: int | None,
    temperature: float | None,
    top_p: float | None,
    max_tokens: int | None,
    fit_duration: bool,
    retries: int,
    dry_run: bool,
    auto_start_server: bool,
    timeout: int,
    concurrency: int = 1,
) -> dict[str, Any]:
    d3 = cfg["drama3"]
    base_url = d3["server_url"].rstrip("/")
    model_id = d3.get("model_id", "drama-3")
    base_opts = dict(d3.get("default_options", {}))
    if temperature is not None:
        base_opts["temperature"] = temperature
    if top_p is not None:
        base_opts["top_p"] = top_p
    if max_tokens is not None:
        base_opts["max_tokens"] = max_tokens

    _, all_rows = read_csv_rows(manifest_csv)
    rows = [r for r in all_rows if (r.get("status") or "ready") in ("ready", "approved")]
    selected_ids = load_id_filter(only_ids, ids_file)
    if selected_ids:
        rows = [r for r in rows if (r.get("audio_id") or "").strip() in selected_ids]
    if limit > 0:
        rows = rows[:limit]

    output_dir.mkdir(parents=True, exist_ok=True)
    ref_wav = reference_audio
    if not dry_run:
        if auto_start_server:
            ensure_server(cfg)
        else:
            ok, msg = check_health(base_url)
            if not ok:
                raise RuntimeError(
                    f"Drama 3 server is not reachable at {base_url} ({msg}). "
                    f"Start it via {d3['server_exe']} or pass --ensure-server."
                )
        ref_wav = prepare_reference_wav(
            reference_audio,
            cfg.get("audio", {}).get("ffmpeg"),
            output_dir.parent / "reference",
        )

    results: list[dict[str, Any]] = [{}] * len(rows)
    generated = 0
    skipped = 0
    failed = 0
    print_lock = threading.Lock()

    def process_one(idx: int, row: dict[str, str]) -> dict[str, Any]:
        aid = (row.get("audio_id") or "").strip()
        tts_input = (row.get("tts_input") or row.get("text") or "").strip()
        dst = output_dir / f"{aid}.wav"
        item: dict[str, Any] = {
            "line_id": row.get("line_id", ""),
            "audio_id": aid,
            "tier": row.get("tier", ""),
            "tts_input": tts_input,
            "output": str(dst),
            "status": "pending",
        }
        if not aid or not tts_input:
            item["status"] = "failed"
            item["error"] = "empty audio_id or tts_input"
            return item

        if dst.exists() and not overwrite:
            item["status"] = "skipped_existing"
            with print_lock:
                print(f"[{idx}/{len(rows)}] skip {aid}", flush=True)
            return item

        if dry_run:
            item["status"] = "dry_run"
            with print_lock:
                print(f"[{idx}/{len(rows)}] dry-run {aid}: {tts_input}", flush=True)
            return item

        req_opts = dict(base_opts)
        if fit_duration and row.get("original_duration_ms"):
            try:
                ms = int(float(row["original_duration_ms"]))
                if ms >= 400:
                    req_opts["duration_sec"] = round(ms / 1000.0, 2)
            except ValueError:
                pass

        last_err = ""
        started = time.time()
        for attempt in range(1, max(1, retries + 1) + 1):
            attempt_opts = dict(req_opts)
            if seed is not None and seed > 0:
                attempt_opts["seed"] = seed + (attempt - 1)
            elif overwrite and attempt > 1:
                attempt_opts["seed"] = random.randint(1, 2_000_000_000)
            try:
                wav_bytes = synthesize_one_http(
                    base_url=base_url,
                    model_id=model_id,
                    text=tts_input,
                    ref_wav=ref_wav,
                    ref_text=reference_text,
                    options=attempt_opts,
                    timeout=timeout,
                )
                tmp = dst.with_suffix(f".part-{uuid.uuid4().hex[:8]}.wav")
                tmp.write_bytes(wav_bytes)
                wav_info = inspect_wav(tmp)
                if wav_info["frames"] <= 0:
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("Generated WAV has 0 frames")
                tmp.replace(dst)
                item["status"] = "generated"
                item["attempts"] = attempt
                item["seconds"] = round(time.time() - started, 2)
                item["wav"] = wav_info
                with print_lock:
                    print(
                        f"[{idx}/{len(rows)}] ok {aid} ({wav_info['duration_ms']}ms in {item['seconds']}s)",
                        flush=True,
                    )
                return item
            except Exception as exc:
                last_err = str(exc)
                if attempt <= retries:
                    with print_lock:
                        print(f"[{idx}/{len(rows)}] retry {attempt}/{retries} {aid}: {last_err}", file=sys.stderr, flush=True)
                    time.sleep(1.0)
        item["status"] = "failed"
        item["error"] = last_err
        with print_lock:
            print(f"[{idx}/{len(rows)}] FAIL {aid}: {last_err}", file=sys.stderr, flush=True)
        return item

    workers = max(1, int(concurrency or 1))
    if workers == 1:
        for idx, row in enumerate(rows, start=1):
            results[idx - 1] = process_one(idx, row)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            fut_map = {pool.submit(process_one, idx, row): idx - 1 for idx, row in enumerate(rows, start=1)}
            for fut in as_completed(fut_map):
                results[fut_map[fut]] = fut.result()

    for item in results:
        if item.get("status") == "generated":
            generated += 1
        elif item.get("status") == "skipped_existing":
            skipped += 1
        elif item.get("status") == "failed":
            failed += 1

    report = {
        "generated_at": now_iso(),
        "service_url": base_url,
        "model_id": model_id,
        "manifest": str(manifest_csv.resolve()),
        "reference_audio": str(ref_wav.resolve()),
        "reference_text": reference_text,
        "requested": len(rows),
        "generated": generated,
        "skipped": skipped,
        "failed": failed,
        "dry_run": dry_run,
        "failed_ids": [r["audio_id"] for r in results if r["status"] == "failed"],
        "results": results,
    }
    write_json(report_path, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_health = sub.add_parser("health", help="Check Drama 3 server health")
    p_health.add_argument("--ensure-server", action="store_true")

    p_gen = sub.add_parser("generate", help="Generate WAVs from manifest.csv via Drama 3")
    p_gen.add_argument("--manifest", required=True, type=Path)
    p_gen.add_argument("--reference-audio", required=True, type=Path)
    p_gen.add_argument("--reference-text", required=True)
    p_gen.add_argument("--output-dir", required=True, type=Path)
    p_gen.add_argument("--report", required=True, type=Path)
    p_gen.add_argument("--only-id", action="append", default=[])
    p_gen.add_argument("--ids-file", type=Path)
    p_gen.add_argument("--limit", type=int, default=0)
    p_gen.add_argument("--overwrite", action="store_true")
    p_gen.add_argument("--seed", type=int, default=None)
    p_gen.add_argument("--temperature", type=float, default=None)
    p_gen.add_argument("--top-p", type=float, default=None)
    p_gen.add_argument("--max-tokens", type=int, default=None)
    p_gen.add_argument("--fit-duration", action="store_true")
    p_gen.add_argument("--retries", type=int, default=2)
    p_gen.add_argument("--dry-run", action="store_true")
    p_gen.add_argument("--ensure-server", action="store_true")
    p_gen.add_argument("--timeout", type=int, default=300)
    p_gen.add_argument("--concurrency", type=int, default=1)

    args = parser.parse_args()
    cfg = load_studio_config(args.config)

    if args.cmd == "health":
        if args.ensure_server:
            res = ensure_server(cfg)
        else:
            ok, body = check_health(cfg["drama3"]["server_url"])
            res = {"ok": ok, "url": cfg["drama3"]["server_url"], "detail": body}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok", True) else 1

    if args.cmd == "generate":
        report = run_batch(
            cfg=cfg,
            manifest_csv=args.manifest,
            reference_audio=args.reference_audio,
            reference_text=args.reference_text,
            output_dir=args.output_dir,
            report_path=args.report,
            only_ids=args.only_id,
            ids_file=args.ids_file,
            limit=args.limit,
            overwrite=args.overwrite,
            seed=args.seed,
            temperature=args.temperature,
            top_p=args.top_p,
            max_tokens=args.max_tokens,
            fit_duration=args.fit_duration,
            retries=args.retries,
            dry_run=args.dry_run,
            auto_start_server=args.ensure_server,
            timeout=args.timeout,
            concurrency=args.concurrency,
        )
        print(
            json.dumps(
                {
                    "requested": report["requested"],
                    "generated": report["generated"],
                    "skipped": report["skipped"],
                    "failed": report["failed"],
                    "failed_ids": report["failed_ids"],
                    "report": str(args.report.resolve()),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if report["failed"] else 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
