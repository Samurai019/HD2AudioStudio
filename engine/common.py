"""Shared helpers for HD2AudioStudio engine tools."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import uuid
import wave
from datetime import datetime
from pathlib import Path
from typing import Any

STUDIO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = STUDIO_ROOT / "config" / "studio.json"


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def timestamp_id(prefix: str = "") -> str:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    return f"{prefix}{stamp}" if prefix else stamp


def load_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {} if default is None else default


def write_json(path: Path, value: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def load_studio_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.is_file():
        raise FileNotFoundError(f"Studio config not found: {cfg_path}")
    return load_json(cfg_path)


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = list(reader.fieldnames or [])
        return fields, list(reader)


def write_csv_rows(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)
    return path


def sha256_bytes(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_wav(path: Path) -> dict[str, Any]:
    with wave.open(str(path), "rb") as audio:
        rate = audio.getframerate()
        frames = audio.getnframes()
        channels = audio.getnchannels()
        width = audio.getsampwidth()
        duration_ms = round(frames * 1000 / rate) if rate else 0
        return {
            "channels": channels,
            "sample_rate_hz": rate,
            "sample_width_bytes": width,
            "bits_per_sample": width * 8,
            "frames": frames,
            "duration_ms": duration_ms,
            "compression": audio.getcomptype(),
        }


def resolve_role_config(config: dict[str, Any], role: str) -> dict[str, Any]:
    roles = config.get("game", {}).get("roles", {})
    if role not in roles:
        raise ValueError(f"Unknown role '{role}'. Available roles: {', '.join(roles)}")
    return roles[role]


def resolve_role_archives(
    config: dict[str, Any],
    *,
    role: str | None = None,
    slot: str | None = None,
    archive_override: str | None = None,
) -> list[Path]:
    if archive_override:
        paths = []
        for raw in str(archive_override).split(","):
            p = Path(raw.strip()).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Archive file not found: {p}")
            paths.append(p)
        return paths
    game_cfg = config.get("game", {})
    data_dir = Path(game_cfg.get("data_dir", ""))
    roles = game_cfg.get("roles", {})
    # Allow passing an NPC role name directly via --slot for convenience
    if not role and slot and slot in roles and slot != "helldiver":
        role = slot
    if role and role != "helldiver":
        rcfg = resolve_role_config(config, role)
        aids = rcfg.get("archives", [])
        if not aids:
            raise ValueError(f"Role '{role}' has no archives configured in studio.json.")
        paths = []
        for aid in aids:
            p = (data_dir / aid).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Game archive not found for role '{role}': {p}")
            paths.append(p)
        return paths
    effective_slot = slot or game_cfg.get("default_slot", "English1")
    return [resolve_archive_path(config, effective_slot, None)]


def resolve_archive_path(config: dict[str, Any], slot: str, archive_override: str | None = None) -> Path:
    if archive_override:
        p = Path(archive_override).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"Archive file not found: {p}")
        return p
    game_cfg = config.get("game", {})
    slot_cfg = game_cfg.get("slots", {}).get(slot, {})
    archive_id = slot_cfg.get("archive_id", "").strip()
    if not archive_id:
        role_cfg = game_cfg.get("roles", {}).get(slot, {})
        role_archives = role_cfg.get("archives", [])
        if role_archives:
            archive_id = role_archives[0].strip()
    data_dir = Path(game_cfg.get("data_dir", ""))
    if not archive_id:
        raise ValueError(
            f"Slot '{slot}' has no archive_id configured in studio.json. "
            "Pass --archive <path_to_16hex_archive> or set game.slots.<slot>.archive_id."
        )
    p = (data_dir / archive_id).resolve()
    if not p.is_file():
        raise FileNotFoundError(f"Game archive not found for slot '{slot}': {p}")
    return p


def sanitize_project_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", name.strip()).strip("._-")
    if not cleaned:
        raise ValueError(f"Invalid project name: {name!r}")
    return cleaned[:80]


def win_no_window_flags() -> int:
    return 0x08000000 if os.name == "nt" else 0
