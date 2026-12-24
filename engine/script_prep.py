#!/usr/bin/env python3
"""Classify HD2 voice lines into 4 tiers and manage Path A / Path B batch scripting."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import load_json, now_iso, read_csv_rows, write_csv_rows, write_json

MANIFEST_FIELDS = [
    "line_id",
    "audio_id",
    "slot",
    "archive_id",
    "tier",
    "subtype",
    "english_text",
    "japanese_text",
    "text",
    "drama3_tags",
    "tts_input",
    "original_duration_ms",
    "status",
    "notes",
]

# Patterns for automatic 4-tier classification based on English source line
DIRECTION_RE = re.compile(
    r"^(north|south|east|west|northeast|northwest|southeast|southwest|north-?east|north-?west|south-?east|south-?west)"
    r"(\s*,?\s*(close|far|distant|ahead|behind))?[.!?]*$",
    re.IGNORECASE,
)
DISTANCE_RE = re.compile(
    r"^(\d+\s*(m|meters?|metres?|clicks?|klicks?)|close|far|distant|near|right here|danger close)[.!?]*$",
    re.IGNORECASE,
)
NUMBER_RE = re.compile(
    r"^(\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|forty|fifty|hundred|thousand)"
    r"(\s*\([^)]*\))?[.!?]*$",
    re.IGNORECASE,
)
NONVERBAL_HINT_RE = re.compile(
    r"\b(scream|screaming|yell|yelling|pain|hurt|grunt|groan|pant|panting|breath|breathing|gasp|cough|coughing|chok|"
    r"laugh|laughing|maniacal|chuckle|sigh|shiver|burn|burning|drown|fall|falling|ragdoll|effort|exertion|death)\b",
    re.IGNORECASE,
)
NONVERBAL_TEXT_RE = re.compile(
    r"^(ah+|aah+|argh+|augh+|ugh+|uh+|uhh+|oh+|ooh+|ow+|ouch+|gah+|grr+|hm+|hmm+|huh|hah+|haha+|hahaha+|"
    r"whoa+|woah+|whew+|phew+|oof+|eek+|ack+|urgh+|ngh+|mhm+|hey|ha)[!?.~…\s]*$",
    re.IGNORECASE,
)
TACTICAL_RE = re.compile(
    r"\b(reload|reloading|last mag|out of ammo|empty|ammo|resupply|supply|reinforce|reinforcing|reinforcement|"
    r"calling in|orbital|eagle|sentry|turret|hellbomb|stratagem|extract|extraction|pelican|shuttle|"
    r"grenade|frag|smoke|fire in the hole|watch out|look out|get down|take cover|friendly fire|"
    r"stim|healing|injured|injury|arm|leg|bleeding|medic|help me|need stims|need supplies|"
    r"spotted|enemy|patrol|heavy|bug|bugs|bot|bots|automaton|terminid|illuminate|squid|nest|hive|fabricator|outpost|objective|bunker|stalker|charger|titan|hulk|tank|gunship|drop ship|bug breach|bot drop|"
    r"follow me|hold position|wait|affirmative|negative|copy|roger|thank you|thanks|sorry|my bad|move|fall back|retreat|push|attack|defend|clear|engaging|contact)\b",
    re.IGNORECASE,
)

# Map common English parenthesized hints to clean Drama 3 style tags
EMOTION_TAG_MAP = {
    "shouting": "[shouting]",
    "yelling": "[shouting]",
    "screaming": "[screaming]",
    "whispering": "[whispering]",
    "quiet": "[whispering]",
    "laughing": "[laughing]",
    "maniacal": "[laughing, excited]",
    "panicked": "[panicked]",
    "panic": "[panicked]",
    "angry": "[angry]",
    "excited": "[excited]",
    "happy": "[happy]",
    "sad": "[sad]",
    "pain": "[in pain]",
    "hurt": "[in pain]",
    "injured": "[in pain]",
    "tired": "[exhausted]",
    "out of breath": "[panting]",
    "panting": "[panting]",
    "urgent": "[urgent]",
    "calm": "[calm]",
    "sarcastic": "[sarcastic]",
    "fear": "[scared]",
    "scared": "[scared]",
}


def strip_parentheses(text: str) -> str:
    return re.sub(r"\([^)]*\)", "", text or "").strip()


def classify_line(english_text: str, emotion_hint: str) -> tuple[str, str]:
    raw = (english_text or "").strip()
    core = strip_parentheses(raw)
    hint = (emotion_hint or "").strip()

    if NUMBER_RE.match(raw) or NUMBER_RE.match(core):
        return "locked", "number"
    if DIRECTION_RE.match(core):
        return "locked", "direction"
    if DISTANCE_RE.match(core):
        return "locked", "distance"

    if not core:
        return "nonverbal", "pure_sfx"
    if NONVERBAL_TEXT_RE.match(core):
        return "nonverbal", "exclamation_sfx"
    if NONVERBAL_HINT_RE.search(hint) and len(core.split()) <= 2:
        return "nonverbal", "reaction_sfx"

    if TACTICAL_RE.search(core):
        return "tactical", "callout"

    return "creative", "personality"


def hint_to_drama3_tags(emotion_hint: str) -> str:
    if not emotion_hint:
        return ""
    tags: list[str] = []
    for part in re.split(r"[,;/]+", emotion_hint):
        key = part.strip().lower()
        if not key:
            continue
        mapped = EMOTION_TAG_MAP.get(key)
        if not mapped:
            # Fuzzy fallback
            for k, v in EMOTION_TAG_MAP.items():
                if k in key:
                    mapped = v
                    break
        if not mapped:
            mapped = f"[{part.strip()}]"
        if mapped not in tags:
            tags.append(mapped)
    return " ".join(tags)


def compose_tts_input(text: str, drama3_tags: str) -> str:
    text = (text or "").strip()
    tags = (drama3_tags or "").strip()
    if not tags:
        return text
    if text.startswith("[") and "]" in text:
        return text
    return f"{tags} {text}".strip()


def recommend_max_chars(duration_ms_str: str, target_lang: str) -> int | None:
    if not duration_ms_str:
        return None
    try:
        ms = int(float(duration_ms_str))
    except ValueError:
        return None
    if ms <= 0:
        return None
    sec = ms / 1000.0
    # CJK roughly 5.5 chars/sec max budget with +35% headroom; Latin roughly 18 chars/sec
    rate = 6.0 if target_lang.lower().startswith(("ja", "zh", "ko")) else 18.0
    return max(6, math.ceil(sec * rate * 1.35))


def cmd_classify(catalog_csv: Path, report_path: Path | None) -> dict[str, Any]:
    fields, rows = read_csv_rows(catalog_csv)
    for col in ("tier", "subtype"):
        if col not in fields:
            fields.append(col)
    tier_counts: Counter[str] = Counter()
    subtype_counts: Counter[str] = Counter()
    for row in rows:
        tier, subtype = classify_line(row.get("english_text", ""), row.get("emotion_hint", ""))
        row["tier"] = tier
        row["subtype"] = subtype
        tier_counts[tier] += 1
        subtype_counts[f"{tier}:{subtype}"] += 1
    write_csv_rows(catalog_csv, fields, rows)
    report = {
        "classified_at": now_iso(),
        "catalog_csv": str(catalog_csv.resolve()),
        "total_rows": len(rows),
        "tiers": dict(tier_counts),
        "subtypes": dict(subtype_counts),
    }
    if report_path:
        write_json(report_path, report)
    return report


def cmd_apply_path_a(
    *,
    catalog_csv: Path,
    out_manifest: Path,
    target_lang: str,
    use_tags: bool,
) -> dict[str, Any]:
    _, rows = read_csv_rows(catalog_csv)
    lang = target_lang.lower()
    if lang not in ("ja", "en", "zh"):
        raise ValueError(
            f"apply-path-a direct copy supports 'ja', 'zh', or 'en'. "
            f"For '{target_lang}', use export-batches -> AI literal translation -> merge-batches."
        )
    out_rows: list[dict[str, Any]] = []
    for row in rows:
        if row.get("status", "ready") != "ready":
            continue
        tier = row.get("tier") or classify_line(row.get("english_text", ""), row.get("emotion_hint", ""))[0]
        subtype = row.get("subtype") or classify_line(row.get("english_text", ""), row.get("emotion_hint", ""))[1]
        if lang == "ja":
            text = (row.get("japanese_text") or "").strip()
        elif lang == "zh":
            text = (row.get("chinese_text") or "").strip()
            if not text:
                raise ValueError("catalog.csv has empty chinese_text; initialize from master_catalog.csv or use export-batches.")
        else:
            text = strip_parentheses(row.get("english_text", ""))
        if not text:
            text = row.get("english_text", "") or row.get("japanese_text", "")
        tags = ""
        if use_tags:
            tags = (row.get("default_tags") or "").strip() or hint_to_drama3_tags(row.get("emotion_hint", ""))
            if tier == "locked":
                if not tags:
                    tags = "[calm, focused]"
                if text and text[-1] not in "!！?？。.":
                    text = text + ("。" if lang in ("ja", "zh") else ".")
        out_rows.append(
            {
                "line_id": row["line_id"],
                "audio_id": row["audio_id"],
                "slot": row.get("slot", "English1"),
                "archive_id": row.get("archive_id", ""),
                "tier": tier,
                "subtype": subtype,
                "english_text": row.get("english_text", ""),
                "japanese_text": row.get("japanese_text", ""),
                "text": text,
                "drama3_tags": tags,
                "tts_input": compose_tts_input(text, tags),
                "original_duration_ms": row.get("original_duration_ms", ""),
                "status": "ready",
                "notes": f"path_a_{lang}",
            }
        )
    write_csv_rows(out_manifest, MANIFEST_FIELDS, out_rows)
    return {"manifest": str(out_manifest.resolve()), "count": len(out_rows), "target_lang": lang}


def cmd_export_batches(
    *,
    catalog_csv: Path,
    out_dir: Path,
    target_lang: str,
    path_mode: str,
    batch_size: int = 80,
) -> dict[str, Any]:
    _, rows = read_csv_rows(catalog_csv)
    ready = [r for r in rows if r.get("status", "ready") == "ready"]
    out_dir.mkdir(parents=True, exist_ok=True)
    batch_files: list[str] = []
    for idx in range(0, len(ready), batch_size):
        chunk = ready[idx : idx + batch_size]
        batch_no = idx // batch_size + 1
        items = []
        for r in chunk:
            tier = r.get("tier") or classify_line(r.get("english_text", ""), r.get("emotion_hint", ""))[0]
            subtype = r.get("subtype") or classify_line(r.get("english_text", ""), r.get("emotion_hint", ""))[1]
            items.append(
                {
                    "audio_id": r["audio_id"],
                    "line_id": r["line_id"],
                    "tier": tier,
                    "subtype": subtype,
                    "english_text": r.get("english_text", ""),
                    "japanese_text": r.get("japanese_text", ""),
                    "chinese_text": r.get("chinese_text", ""),
                    "emotion_hint": r.get("emotion_hint", ""),
                    "suggested_tags": (r.get("default_tags") or "").strip() or hint_to_drama3_tags(r.get("emotion_hint", "")) or ("[calm, focused]" if tier == "locked" else ""),
                    "original_duration_ms": r.get("original_duration_ms", ""),
                    "max_chars_hint": recommend_max_chars(r.get("original_duration_ms", ""), target_lang),
                }
            )
        batch_path = out_dir / f"batch_{batch_no:02d}.json"
        write_json(
            batch_path,
            {
                "batch_index": batch_no,
                "path_mode": path_mode,
                "target_language": target_lang,
                "count": len(items),
                "instructions": (
                    "Return a JSON array or {'items': [...]} where each entry has: "
                    "audio_id, text (final spoken line in target language), drama3_tags (optional e.g. '[shouting]'), "
                    "and optional notes. Keep 'locked' tier strictly faithful (numbers/directions/distances)."
                ),
                "items": items,
            },
        )
        batch_files.append(str(batch_path))
    return {"batch_count": len(batch_files), "total_rows": len(ready), "files": batch_files}


def cmd_merge_batches(
    *,
    catalog_csv: Path,
    batches_out_dir: Path,
    out_manifest: Path,
    target_lang: str,
    report_path: Path | None,
) -> dict[str, Any]:
    _, catalog_rows = read_csv_rows(catalog_csv)
    ready_catalog = [r for r in catalog_rows if r.get("status", "ready") == "ready"]

    merged_by_id: dict[str, dict[str, Any]] = {}
    batch_files = sorted(batches_out_dir.glob("*.json"))
    for bf in batch_files:
        payload = load_json(bf)
        items = payload.get("items", payload) if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError(f"Batch file {bf} must contain a JSON list or {{'items': [...]}}")
        for item in items:
            aid = str(item.get("audio_id", "")).strip()
            if aid:
                merged_by_id[aid] = item

    out_rows: list[dict[str, Any]] = []
    missing_ids: list[str] = []
    empty_text_ids: list[str] = []
    budget_warnings: list[dict[str, Any]] = []

    for r in ready_catalog:
        aid = r["audio_id"]
        tier = r.get("tier") or classify_line(r.get("english_text", ""), r.get("emotion_hint", ""))[0]
        subtype = r.get("subtype") or classify_line(r.get("english_text", ""), r.get("emotion_hint", ""))[1]
        entry = merged_by_id.get(aid)
        if not entry:
            missing_ids.append(aid)
            continue
        text = str(entry.get("text", "")).strip()
        tags = str(entry.get("drama3_tags", "")).strip()
        status = str(entry.get("status", "ready")).strip() or "ready"
        if not text and status == "ready":
            empty_text_ids.append(aid)
        budget = recommend_max_chars(r.get("original_duration_ms", ""), target_lang)
        if budget and len(text) > budget:
            budget_warnings.append(
                {
                    "audio_id": aid,
                    "tier": tier,
                    "chars": len(text),
                    "budget": budget,
                    "text": text,
                }
            )
        out_rows.append(
            {
                "line_id": r["line_id"],
                "audio_id": aid,
                "slot": r.get("slot", "English1"),
                "archive_id": r.get("archive_id", ""),
                "tier": tier,
                "subtype": subtype,
                "english_text": r.get("english_text", ""),
                "japanese_text": r.get("japanese_text", ""),
                "text": text,
                "drama3_tags": tags,
                "tts_input": compose_tts_input(text, tags),
                "original_duration_ms": r.get("original_duration_ms", ""),
                "status": status,
                "notes": str(entry.get("notes", "")).strip(),
            }
        )

    write_csv_rows(out_manifest, MANIFEST_FIELDS, out_rows)
    report = {
        "merged_at": now_iso(),
        "batch_files": len(batch_files),
        "expected_rows": len(ready_catalog),
        "merged_rows": len(out_rows),
        "missing_ids": missing_ids,
        "empty_text_ids": empty_text_ids,
        "char_budget_warnings": budget_warnings,
        "manifest": str(out_manifest.resolve()),
    }
    if report_path:
        write_json(report_path, report)
    return report


def cmd_select_sample(manifest_csv: Path, out_json: Path, count: int = 12) -> dict[str, Any]:
    _, rows = read_csv_rows(manifest_csv)
    ready = [r for r in rows if r.get("status", "ready") == "ready"]
    quotas = [("creative", 4), ("tactical", 4), ("locked", 2), ("nonverbal", 2)]
    picked: list[dict[str, str]] = []
    picked_ids: set[str] = set()

    for tier, quota in quotas:
        candidates = [r for r in ready if r.get("tier") == tier and r["audio_id"] not in picked_ids]
        # Prefer lines with diverse emotion tags first
        candidates.sort(key=lambda r: (0 if r.get("drama3_tags") else 1, r["line_id"]))
        step = max(1, len(candidates) // max(1, quota))
        for c in candidates[::step][:quota]:
            picked.append(c)
            picked_ids.add(c["audio_id"])

    for r in ready:
        if len(picked) >= count:
            break
        if r["audio_id"] not in picked_ids:
            picked.append(r)
            picked_ids.add(r["audio_id"])

    picked = picked[:count]
    result = {
        "selected_at": now_iso(),
        "count": len(picked),
        "audio_ids": [r["audio_id"] for r in picked],
        "items": [
            {
                "audio_id": r["audio_id"],
                "tier": r.get("tier", ""),
                "subtype": r.get("subtype", ""),
                "english_text": r.get("english_text", ""),
                "tts_input": r.get("tts_input", r.get("text", "")),
            }
            for r in picked
        ],
    }
    write_json(out_json, result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_cls = sub.add_parser("classify", help="Classify catalog.csv rows into 4 tiers")
    p_cls.add_argument("--catalog", required=True, type=Path)
    p_cls.add_argument("--report", type=Path)

    p_pa = sub.add_parser("apply-path-a", help="Build Path A manifest directly for ja/en from catalog.csv")
    p_pa.add_argument("--catalog", required=True, type=Path)
    p_pa.add_argument("--out", required=True, type=Path)
    p_pa.add_argument("--lang", default="ja")
    p_pa.add_argument("--no-tags", action="store_true")

    p_exp = sub.add_parser("export-batches", help="Export catalog.csv into JSON batches for AI scripting")
    p_exp.add_argument("--catalog", required=True, type=Path)
    p_exp.add_argument("--out-dir", required=True, type=Path)
    p_exp.add_argument("--lang", default="zh")
    p_exp.add_argument("--path-mode", choices=("A", "B"), default="B")
    p_exp.add_argument("--batch-size", type=int, default=80)

    p_mrg = sub.add_parser("merge-batches", help="Merge AI-authored JSON batches into manifest.csv")
    p_mrg.add_argument("--catalog", required=True, type=Path)
    p_mrg.add_argument("--batches-dir", required=True, type=Path)
    p_mrg.add_argument("--out", required=True, type=Path)
    p_mrg.add_argument("--lang", default="zh")
    p_mrg.add_argument("--report", type=Path)

    p_smp = sub.add_parser("select-sample", help="Select representative audio IDs for quick audition")
    p_smp.add_argument("--manifest", required=True, type=Path)
    p_smp.add_argument("--out", required=True, type=Path)
    p_smp.add_argument("--count", type=int, default=12)

    args = parser.parse_args()
    if args.cmd == "classify":
        res = cmd_classify(args.catalog, args.report)
    elif args.cmd == "apply-path-a":
        res = cmd_apply_path_a(
            catalog_csv=args.catalog,
            out_manifest=args.out,
            target_lang=args.lang,
            use_tags=not args.no_tags,
        )
    elif args.cmd == "export-batches":
        res = cmd_export_batches(
            catalog_csv=args.catalog,
            out_dir=args.out_dir,
            target_lang=args.lang,
            path_mode=args.path_mode,
            batch_size=args.batch_size,
        )
    elif args.cmd == "merge-batches":
        res = cmd_merge_batches(
            catalog_csv=args.catalog,
            batches_out_dir=args.batches_dir,
            out_manifest=args.out,
            target_lang=args.lang,
            report_path=args.report,
        )
    elif args.cmd == "select-sample":
        res = cmd_select_sample(args.manifest, args.out, args.count)
    else:
        raise ValueError(f"Unknown command: {args.cmd}")

    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
