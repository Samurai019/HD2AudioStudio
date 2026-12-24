#!/usr/bin/env python3
"""HD2AudioStudio catalog, workbook parser, and game archive diff/update tool."""
from __future__ import annotations

import argparse
import csv
import json
import os
import posixpath
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (
    STUDIO_ROOT,
    load_json,
    load_studio_config,
    now_iso,
    read_csv_rows,
    resolve_archive_path,
    resolve_role_config,
    sanitize_project_name,
    sha256_bytes,
    sha256_file,
    win_no_window_flags,
    write_csv_rows,
    write_json,
)

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

NON_EMOTION_HINTS = {
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "?",
}

CATALOG_FIELDS = [
    "line_id",
    "audio_id",
    "slot",
    "archive_id",
    "english_text",
    "japanese_text",
    "chinese_text",
    "emotion_hint",
    "default_tags",
    "original_duration_ms",
    "original_bytes",
    "source_row",
    "status",
    "tier",
    "subtype",
    "notes",
]


def _tag(ns: str, name: str) -> str:
    return f"{{{ns}}}{name}"


def _col_number(cell_ref: str) -> int:
    match = re.match(r"([A-Z]+)", cell_ref.upper())
    if not match:
        raise ValueError(f"Invalid cell reference: {cell_ref}")
    result = 0
    for ch in match.group(1):
        result = result * 26 + ord(ch) - ord("A") + 1
    return result


def _cell_text(cell: ET.Element, shared_strings: list[str]) -> str:
    cell_type = cell.attrib.get("t", "")
    if cell_type == "inlineStr":
        inline = cell.find(_tag(MAIN_NS, "is"))
        return "".join(inline.itertext()) if inline is not None else ""
    value = cell.find(_tag(MAIN_NS, "v"))
    raw = value.text if value is not None and value.text is not None else ""
    if cell_type == "s" and raw:
        return shared_strings[int(raw)]
    return raw


def _read_xlsx_sheet(xlsx_path: Path, sheet_name: str) -> list[dict[int, str]]:
    with zipfile.ZipFile(xlsx_path) as zf:
        try:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in ss_root.findall(_tag(MAIN_NS, "si"))]
        except KeyError:
            shared = []
        wb = ET.fromstring(zf.read("xl/workbook.xml"))
        rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rel_map = {r.attrib["Id"]: r.attrib["Target"] for r in rels.findall(_tag(PACKAGE_REL_NS, "Relationship"))}
        sheets = wb.find(_tag(MAIN_NS, "sheets"))
        resolved: dict[str, str] = {}
        if sheets is not None:
            for sh in sheets.findall(_tag(MAIN_NS, "sheet")):
                target = rel_map[sh.attrib[f"{{{REL_NS}}}id"]]
                target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join("xl", target))
                resolved[sh.attrib["name"]] = target
        if sheet_name not in resolved:
            raise ValueError(f"Sheet '{sheet_name}' not found. Available: {', '.join(resolved)}")
        root = ET.fromstring(zf.read(resolved[sheet_name]))
        sheet_data = root.find(_tag(MAIN_NS, "sheetData"))
        rows: list[dict[int, str]] = []
        if sheet_data is None:
            return rows
        for row in sheet_data.findall(_tag(MAIN_NS, "row")):
            vals: dict[int, str] = {}
            for cell in row.findall(_tag(MAIN_NS, "c")):
                ref = cell.attrib.get("r", "")
                if ref:
                    vals[_col_number(ref)] = _cell_text(cell, shared)
            rows.append(vals)
        return rows


def extract_emotion_hint(english_text: str) -> str:
    hints: list[str] = []
    for match in re.findall(r"\(([^()]*)\)", english_text or ""):
        hint = " ".join(match.split()).strip()
        if not hint or hint.lower() in NON_EMOTION_HINTS:
            continue
        if not re.search(r"[A-Za-z]", hint):
            continue
        if hint not in hints:
            hints.append(hint)
    return ", ".join(hints)


def _resolve_header_col(headers: dict[int, str], selector: str) -> int:
    # Allow either exact header name (e.g. "English1", "英语文本") or Excel column letters (e.g. "E")
    for col_idx, name in headers.items():
        if name.strip() == selector.strip():
            return col_idx
    if re.fullmatch(r"[A-Za-z]{1,3}", selector.strip()):
        return _col_number(selector.strip())
    raise ValueError(f"Column '{selector}' not found in workbook headers: {list(headers.values())[:20]}")


def _load_inventory_lookup(path: Path | None) -> dict[str, dict[str, Any]]:
    if not path or not path.is_file():
        return {}
    if path.suffix.lower() == ".json":
        data = load_json(path)
        entries = data.get("entries", {})
        return {str(k): v for k, v in entries.items()}
    _, rows = read_csv_rows(path)
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        aid = (row.get("audio_id") or "").strip()
        if aid:
            out[aid] = {
                "duration_ms": (row.get("original_duration_ms") or "").strip(),
                "bytes": (row.get("original_bytes") or "").strip(),
            }
    return out


def parse_workbook(
    *,
    xlsx: Path,
    out_csv: Path,
    slot: str = "English1",
    sheet_name: str = "ID表",
    english_col: str = "英语文本",
    japanese_col: str = "日语文本",
    inventory_path: Path | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    rows = _read_xlsx_sheet(xlsx, sheet_name)
    if not rows:
        raise ValueError(f"Workbook sheet '{sheet_name}' is empty")
    headers = {k: v.strip() for k, v in rows[0].items() if v.strip()}
    col_slot = _resolve_header_col(headers, slot)
    col_en = _resolve_header_col(headers, english_col)
    col_ja = _resolve_header_col(headers, japanese_col)
    inv = _load_inventory_lookup(inventory_path)

    output: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicates: list[str] = []
    unresolved: list[int] = []

    for excel_row, values in enumerate(rows[1:], start=2):
        audio_id = (values.get(col_slot) or "").strip()
        en = (values.get(col_en) or "").strip()
        ja = (values.get(col_ja) or "").strip()
        if not audio_id and not en and not ja:
            continue
        if audio_id:
            if audio_id in seen_ids:
                duplicates.append(audio_id)
            seen_ids.add(audio_id)
        status = "ready" if (audio_id and re.fullmatch(r"\d+", audio_id) and (en or ja)) else "unresolved"
        if status != "ready":
            unresolved.append(excel_row)
        inv_entry = inv.get(audio_id, {})
        output.append(
            {
                "line_id": f"{slot.lower()}_{len(output) + 1:04d}",
                "audio_id": audio_id,
                "slot": slot,
                "english_text": en,
                "japanese_text": ja,
                "emotion_hint": extract_emotion_hint(en),
                "original_duration_ms": str(inv_entry.get("duration_ms", "")),
                "original_bytes": str(inv_entry.get("bytes", "")),
                "source_row": str(excel_row),
                "status": status,
                "tier": "",
                "subtype": "",
                "notes": "",
            }
        )

    write_csv_rows(out_csv, CATALOG_FIELDS, output)
    inv_ids = set(inv)
    out_ids = {r["audio_id"] for r in output if r["audio_id"]}
    report = {
        "generated_at": now_iso(),
        "workbook": str(xlsx.resolve()),
        "sheet": sheet_name,
        "slot": slot,
        "total_rows": len(output),
        "ready_rows": sum(1 for r in output if r["status"] == "ready"),
        "unresolved_rows": unresolved,
        "duplicate_audio_ids": sorted(set(duplicates)),
        "workbook_ids_not_in_inventory": sorted(out_ids - inv_ids) if inv else [],
        "inventory_ids_not_in_workbook": sorted(inv_ids - out_ids) if inv else [],
        "out_csv": str(out_csv.resolve()),
    }
    if report_path:
        write_json(report_path, report)
    return report


def _load_hd2_mod(archive_path: Path):
    vendor_dir = STUDIO_ROOT / "vendor" / "hd2_audio_modder"
    if str(vendor_dir) not in sys.path:
        sys.path.insert(0, str(vendor_dir))
    old_cwd = Path.cwd()
    tmp_dir = Path(tempfile.mkdtemp(prefix="hd2_scan_"))
    try:
        os.chdir(tmp_dir)
        import core
        import env
        import slim
        from backend.db import SQLiteDatabase

        db = SQLiteDatabase(lambda: sqlite3.connect(":memory:"))
        db.cursor.execute("CREATE TABLE sound (wwise_short_id INTEGER)")
        mod = core.Mod("HD2AudioStudio", db)
        env.set_data_path(str(archive_path.parent))
        slim.slim_init(str(archive_path.parent))
        if not mod.load_archive_file(str(archive_path)):
            raise RuntimeError(f"Failed to load game archive: {archive_path}")
        return mod
    finally:
        os.chdir(old_cwd)
        shutil.rmtree(tmp_dir, ignore_errors=True)


def scan_archive(archive_path: Path, slot: str, out_json: Path | None = None) -> dict[str, Any]:
    archive_path = archive_path.resolve()
    if not archive_path.is_file() or not re.fullmatch(r"[0-9a-fA-F]{16}", archive_path.name):
        raise ValueError(f"Expected 16-hex original game archive file, got: {archive_path}")
    mod = _load_hd2_mod(archive_path)
    sources = mod.get_audio_sources()
    entries: dict[str, dict[str, Any]] = {}
    for _, src in sources.items():
        aid = str(src.get_id())
        data = src.get_data()
        entries[aid] = {
            "audio_id": aid,
            "resource_id": str(src.get_resource_id()),
            "short_id": str(src.get_short_id()),
            "bytes": len(data),
            "sha256": sha256_bytes(data),
        }
    snapshot = {
        "scanned_at": now_iso(),
        "slot": slot,
        "archive_id": archive_path.name,
        "archive_path": str(archive_path),
        "count": len(entries),
        "entries": entries,
    }
    if out_json:
        write_json(out_json, snapshot)
    return snapshot


def diff_archive(
    *,
    archive_path: Path,
    slot: str,
    baseline_json: Path | None,
    catalog_csv: Path | None,
    save_baseline: Path | None,
    report_path: Path | None,
) -> dict[str, Any]:
    current = scan_archive(archive_path, slot, out_json=save_baseline)
    cur_entries = current["entries"]
    cur_ids = set(cur_entries)

    baseline_entries = load_json(baseline_json, {}).get("entries", {}) if baseline_json and baseline_json.is_file() else {}
    base_ids = set(baseline_entries)

    catalog_ids: set[str] = set()
    if catalog_csv and catalog_csv.is_file():
        _, rows = read_csv_rows(catalog_csv)
        catalog_ids = {(r.get("audio_id") or "").strip() for r in rows if (r.get("audio_id") or "").strip()}

    added_vs_baseline = sorted(cur_ids - base_ids) if base_ids else []
    removed_vs_baseline = sorted(base_ids - cur_ids) if base_ids else []
    changed_vs_baseline = (
        sorted(aid for aid in (cur_ids & base_ids) if cur_entries[aid]["sha256"] != baseline_entries[aid].get("sha256"))
        if base_ids
        else []
    )
    unmapped_in_catalog = sorted(cur_ids - catalog_ids) if catalog_ids else []
    missing_in_game = sorted(catalog_ids - cur_ids) if catalog_ids else []

    report = {
        "checked_at": now_iso(),
        "slot": slot,
        "archive_id": archive_path.name,
        "current_count": len(cur_ids),
        "baseline_count": len(base_ids),
        "catalog_count": len(catalog_ids),
        "added_vs_baseline": added_vs_baseline,
        "removed_vs_baseline": removed_vs_baseline,
        "changed_vs_baseline": changed_vs_baseline,
        "unmapped_in_catalog": unmapped_in_catalog,
        "missing_in_game": missing_in_game,
    }
    if report_path:
        write_json(report_path, report)
    return report


def extract_audio_ids(
    *,
    archive_path: Path,
    audio_ids: list[str],
    out_dir: Path,
    ffmpeg: str | None = None,
    vgmstream_cli: str | None = None,
    keep_wem: bool = True,
) -> dict[str, Any]:
    mod = _load_hd2_mod(archive_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[dict[str, Any]] = []
    missing: list[str] = []
    for aid in audio_ids:
        try:
            src = mod.get_audio_source(int(aid))
        except Exception:
            missing.append(aid)
            continue
        wem_path = out_dir / f"{aid}.wem"
        wem_path.write_bytes(bytes(src.get_data()))
        item: dict[str, Any] = {"audio_id": aid, "wem": str(wem_path) if keep_wem else None, "wav": None}
        wav_path = out_dir / f"{aid}.wav"
        decoded = False
        if vgmstream_cli and Path(vgmstream_cli).is_file():
            res = subprocess.run(
                [str(vgmstream_cli), "-o", str(wav_path), str(wem_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                creationflags=win_no_window_flags(),
            )
            if res.returncode == 0 and wav_path.is_file():
                item["wav"] = str(wav_path)
                decoded = True
        if not decoded and ffmpeg and Path(ffmpeg).is_file():
            res = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(wem_path), str(wav_path)],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                creationflags=win_no_window_flags(),
            )
            if res.returncode == 0 and wav_path.is_file():
                item["wav"] = str(wav_path)
                decoded = True
        if not keep_wem and decoded:
            wem_path.unlink(missing_ok=True)
        extracted.append(item)
    return {"extracted_count": len(extracted), "missing": missing, "items": extracted}


def build_catalog_from_master(
    *,
    master_csv: Path,
    out_csv: Path,
    slot: str = "English1",
    role: str = "helldiver",
    default_archive_id: str = "",
    inventory_path: Path | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    fields, rows = read_csv_rows(master_csv)
    is_role_catalog = "audio_id" in fields and slot not in fields
    if not is_role_catalog and slot not in fields:
        raise ValueError(f"Slot '{slot}' column not found in {master_csv.name} (available: {fields})")
    inv = _load_inventory_lookup(inventory_path)
    output: list[dict[str, Any]] = []
    for idx, r in enumerate(rows, start=1):
        aid = (r.get("audio_id") if is_role_catalog else r.get(slot) or "").strip()
        if not aid:
            continue
        inv_entry = inv.get(aid, {})
        dur = (r.get("original_duration_ms") or "").strip() or str(inv_entry.get("duration_ms", ""))
        orig_bytes = (r.get("original_bytes") or "").strip() or str(inv_entry.get("bytes", ""))
        arch_id = (r.get("archive_id") or "").strip() or default_archive_id
        effective_slot = role if is_role_catalog else slot
        output.append(
            {
                "line_id": f"{effective_slot.lower()}_{idx:04d}",
                "audio_id": aid,
                "slot": effective_slot,
                "archive_id": arch_id,
                "english_text": (r.get("english_text") or "").strip(),
                "japanese_text": (r.get("japanese_text") or "").strip(),
                "chinese_text": (r.get("chinese_text") or "").strip(),
                "emotion_hint": (r.get("emotion_hint") or "").strip(),
                "default_tags": (r.get("default_tags") or "").strip(),
                "original_duration_ms": dur,
                "original_bytes": orig_bytes,
                "source_row": str(r.get("row_id") or idx),
                "status": "ready" if re.fullmatch(r"\d+", aid) else "unresolved",
                "tier": (r.get("tier") or "").strip(),
                "subtype": (r.get("subtype") or "").strip(),
                "notes": (r.get("subrole") or r.get("source_status") or "from_master_catalog").strip(),
            }
        )
    write_csv_rows(out_csv, CATALOG_FIELDS, output)
    report = {
        "generated_at": now_iso(),
        "source": str(master_csv.resolve()),
        "role": role,
        "slot": role if is_role_catalog else slot,
        "total_rows": len(output),
        "ready_rows": sum(1 for r in output if r["status"] == "ready"),
        "out_csv": str(out_csv.resolve()),
    }
    if report_path:
        write_json(report_path, report)
    return report


def init_project(
    *,
    config: dict[str, Any],
    project_name: str,
    role: str = "helldiver",
    slot: str = "English1",
    target_language: str,
    path_mode: str,
    reference_audio: Path,
    reference_text: str,
    persona: str,
    workbook: Path | None,
    inventory: Path | None,
) -> dict[str, Any]:
    safe_name = sanitize_project_name(project_name)
    proj_dir = STUDIO_ROOT / "projects" / safe_name
    for sub in ("reference", "batches/in", "batches/out", "draft", "audio", "reports", "exports"):
        (proj_dir / sub).mkdir(parents=True, exist_ok=True)

    ref_src = reference_audio.resolve()
    if not ref_src.is_file():
        raise FileNotFoundError(f"Reference audio not found: {ref_src}")
    ref_dst = proj_dir / "reference" / ref_src.name
    if ref_src != ref_dst:
        shutil.copy2(ref_src, ref_dst)

    cat_csv = proj_dir / "catalog.csv"
    roles_cfg = config.get("game", {}).get("roles", {})
    role_cfg = roles_cfg.get(role, {})
    is_npc_role = role != "helldiver" and bool(role_cfg)
    effective_slot = role if is_npc_role else slot

    if is_npc_role:
        master_path = Path(role_cfg["catalog_csv"]).resolve()
        default_arch = (role_cfg.get("archives") or [""])[0]
        archives_list = list(role_cfg.get("archives") or [])
    else:
        master_cfg = config.get("catalog", {}).get("master_catalog_csv", "")
        master_path = Path(master_cfg).resolve() if master_cfg else None
        default_arch = config.get("game", {}).get("slots", {}).get(slot, {}).get("archive_id", "")
        archives_list = [default_arch] if default_arch else []

    wb_path = (workbook or Path(config["catalog"]["workbook_xlsx"])).resolve()

    if workbook is None and master_path and master_path.is_file():
        parse_report = build_catalog_from_master(
            master_csv=master_path,
            out_csv=cat_csv,
            slot=effective_slot,
            role=role,
            default_archive_id=default_arch,
            inventory_path=inventory,
            report_path=proj_dir / "reports" / "catalog_parse.json",
        )
        source_ref = str(master_path)
    else:
        parse_report = parse_workbook(
            xlsx=wb_path,
            out_csv=cat_csv,
            slot=slot,
            sheet_name=config["catalog"].get("sheet_name", "ID表"),
            english_col=config["catalog"].get("english_column", "英语文本"),
            japanese_col=config["catalog"].get("japanese_column", "日语文本"),
            inventory_path=inventory,
            report_path=proj_dir / "reports" / "catalog_parse.json",
        )
        source_ref = str(wb_path)

    meta = {
        "project_name": safe_name,
        "created_at": now_iso(),
        "updated_at": now_iso(),
        "role": role,
        "slot": effective_slot,
        "archives": archives_list,
        "target_language": target_language,
        "path_mode": path_mode,
        "reference_audio": str(ref_dst),
        "reference_audio_sha256": sha256_file(ref_dst),
        "reference_text": reference_text,
        "persona": persona,
        "catalog_source": source_ref,
        "catalog_csv": str(cat_csv),
        "catalog_ready_rows": parse_report["ready_rows"],
    }
    write_json(proj_dir / "project.json", meta)
    return {"project_dir": str(proj_dir), "meta": meta, "parse_report": parse_report}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None, help="Path to studio.json")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_wb = sub.add_parser("parse-workbook", help="Parse multi-language xlsx into standard catalog.csv")
    p_wb.add_argument("--xlsx", type=Path)
    p_wb.add_argument("--out", required=True, type=Path)
    p_wb.add_argument("--slot", default="English1")
    p_wb.add_argument("--sheet", default="ID表")
    p_wb.add_argument("--english-col", default="英语文本")
    p_wb.add_argument("--japanese-col", default="日语文本")
    p_wb.add_argument("--inventory", type=Path)
    p_wb.add_argument("--report", type=Path)

    p_scan = sub.add_parser("scan-archive", help="Scan a game archive headlessly for all audio IDs")
    p_scan.add_argument("--slot", default="English1")
    p_scan.add_argument("--archive", type=str)
    p_scan.add_argument("--out", required=True, type=Path)

    p_diff = sub.add_parser("diff-archive", help="Compare latest game archive against baseline and catalog")
    p_diff.add_argument("--slot", default="English1")
    p_diff.add_argument("--archive", type=str)
    p_diff.add_argument("--baseline", type=Path)
    p_diff.add_argument("--catalog", type=Path)
    p_diff.add_argument("--save-baseline", type=Path)
    p_diff.add_argument("--report", type=Path)

    p_ext = sub.add_parser("extract-audio", help="Extract specific audio_ids from game archive as .wem (and .wav if decodable)")
    p_ext.add_argument("--slot", default="English1")
    p_ext.add_argument("--archive", type=str)
    p_ext.add_argument("--ids", required=True, nargs="+")
    p_ext.add_argument("--out-dir", required=True, type=Path)

    p_init = sub.add_parser("init-project", help="Initialize a new voice mod project workspace")
    p_init.add_argument("--name", required=True)
    p_init.add_argument("--role", default="helldiver", help="Target role (helldiver, mission_control, democracy_officer, eagle1, pelican1, buzzard1, ship_master, service_tech)")
    p_init.add_argument("--slot", default="English1")
    p_init.add_argument("--lang", default="ja", help="Target language code, e.g. ja, zh, en, ko")
    p_init.add_argument("--path-mode", choices=("A", "B"), default="A")
    p_init.add_argument("--reference-audio", required=True, type=Path)
    p_init.add_argument("--reference-text", required=True)
    p_init.add_argument("--persona", default="")
    p_init.add_argument("--workbook", type=Path)
    p_init.add_argument("--inventory", type=Path)

    sub.add_parser("list-roles", help="List all configured voice roles and their catalog status")

    args = parser.parse_args()
    cfg = load_studio_config(args.config)

    if args.cmd == "parse-workbook":
        xlsx = args.xlsx or Path(cfg["catalog"]["workbook_xlsx"])
        res = parse_workbook(
            xlsx=xlsx,
            out_csv=args.out,
            slot=args.slot,
            sheet_name=args.sheet,
            english_col=args.english_col,
            japanese_col=args.japanese_col,
            inventory_path=args.inventory,
            report_path=args.report,
        )
    elif args.cmd == "scan-archive":
        arch = resolve_archive_path(cfg, args.slot, args.archive)
        res = scan_archive(arch, args.slot, args.out)
    elif args.cmd == "diff-archive":
        arch = resolve_archive_path(cfg, args.slot, args.archive)
        baseline = args.baseline or (Path(cfg["catalog"]["baselines_dir"]) / f"{args.slot}_{arch.name}.json")
        res = diff_archive(
            archive_path=arch,
            slot=args.slot,
            baseline_json=baseline,
            catalog_csv=args.catalog,
            save_baseline=args.save_baseline,
            report_path=args.report,
        )
    elif args.cmd == "extract-audio":
        arch = resolve_archive_path(cfg, args.slot, args.archive)
        res = extract_audio_ids(
            archive_path=arch,
            audio_ids=args.ids,
            out_dir=args.out_dir,
            ffmpeg=cfg.get("audio", {}).get("ffmpeg"),
            vgmstream_cli=cfg.get("audio", {}).get("vgmstream_cli"),
        )
    elif args.cmd == "init-project":
        res = init_project(
            config=cfg,
            project_name=args.name,
            role=args.role,
            slot=args.slot,
            target_language=args.lang,
            path_mode=args.path_mode,
            reference_audio=args.reference_audio,
            reference_text=args.reference_text,
            persona=args.persona,
            workbook=args.workbook,
            inventory=args.inventory,
        )
    elif args.cmd == "list-roles":
        roles_out = {}
        for rkey, rcfg in cfg.get("game", {}).get("roles", {}).items():
            cpath = Path(rcfg.get("catalog_csv", ""))
            roles_out[rkey] = {
                "display_name": rcfg.get("display_name", rkey),
                "catalog_csv": str(cpath),
                "catalog_exists": cpath.is_file(),
                "archives": rcfg.get("archives", rcfg.get("slots", [])),
                "audition_count": rcfg.get("audition_count", 12),
                "comms_style": rcfg.get("comms_style", "squad_peer"),
            }
        res = {"roles": roles_out}
    else:
        raise ValueError(f"Unknown command: {args.cmd}")

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
