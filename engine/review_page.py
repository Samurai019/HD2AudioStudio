#!/usr/bin/env python3
"""Generate an interactive 4-column HTML audition/review page (Original vs New)."""
from __future__ import annotations

import argparse
import html
import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import inspect_wav, load_json, load_studio_config, now_iso, read_csv_rows


def _to_file_uri(path: Path) -> str:
    return path.resolve().as_uri()


def _safe_duration_ms(wav_path: Path | None) -> int | None:
    if not wav_path or not wav_path.is_file():
        return None
    try:
        return int(inspect_wav(wav_path)["duration_ms"])
    except Exception:
        return None


def build_review_page(
    *,
    manifest_csv: Path,
    new_audio_dir: Path,
    original_audio_dir: Path | None,
    out_html: Path,
    title: str = "HD2AudioStudio 语音对比试听台",
) -> dict[str, Any]:
    _, rows = read_csv_rows(manifest_csv)
    ready = [r for r in rows if (r.get("status") or "ready") in ("ready", "approved")]

    records: list[dict[str, Any]] = []
    orig_found = 0
    new_found = 0

    for idx, r in enumerate(ready, start=1):
        aid = (r.get("audio_id") or "").strip()
        new_wav = new_audio_dir / f"{aid}.wav"
        orig_wav = (original_audio_dir / f"{aid}.wav") if original_audio_dir else None

        new_url = ""
        new_ms = None
        if new_wav.is_file():
            new_found += 1
            new_ms = _safe_duration_ms(new_wav)
            try:
                new_url = os.path.relpath(new_wav.resolve(), out_html.parent.resolve()).replace("\\", "/")
            except ValueError:
                new_url = _to_file_uri(new_wav)

        orig_url = ""
        orig_ms = None
        if orig_wav and orig_wav.is_file():
            orig_found += 1
            orig_ms = _safe_duration_ms(orig_wav)
            try:
                orig_url = os.path.relpath(orig_wav.resolve(), out_html.parent.resolve()).replace("\\", "/")
            except ValueError:
                orig_url = _to_file_uri(orig_wav)
        elif (r.get("original_duration_ms") or "").strip():
            try:
                orig_ms = int(float(r["original_duration_ms"]))
            except ValueError:
                orig_ms = None

        records.append(
            {
                "idx": idx,
                "audio_id": aid,
                "tier": (r.get("tier") or "creative").strip(),
                "subtype": (r.get("subtype") or "").strip(),
                "english_text": (r.get("english_text") or "").strip(),
                "japanese_text": (r.get("japanese_text") or "").strip(),
                "new_text": (r.get("text") or "").strip(),
                "tags": (r.get("drama3_tags") or "").strip(),
                "orig_url": orig_url,
                "orig_ms": orig_ms,
                "new_url": new_url,
                "new_ms": new_ms,
            }
        )

    data_json = json.dumps(records, ensure_ascii=False).replace("</", "<\\/")
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: #0d1016; --panel: #151a24; --border: #252d3d; --text: #e6edf7;
    --muted: #8b98b1; --accent: #f5c542; --green: #3ddc97; --red: #ff6b6b;
    --blue: #58a6ff; --purple: #bc8cff;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; background: var(--bg); color: var(--text); }}
  header {{ position: sticky; top: 0; z-index: 20; background: rgba(13,16,22,0.95); backdrop-filter: blur(8px); border-bottom: 1px solid var(--border); padding: 14px 20px; }}
  .top-row {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
  h1 {{ margin: 0; font-size: 18px; color: var(--accent); letter-spacing: 0.3px; }}
  .meta {{ font-size: 12px; color: var(--muted); }}
  .controls {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; align-items: center; }}
  input[type="search"] {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 7px 10px; width: 280px; outline: none; }}
  input[type="search"]:focus {{ border-color: var(--accent); }}
  .btn {{ background: var(--panel); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }}
  .btn:hover {{ border-color: var(--accent); }}
  .btn.active {{ background: var(--accent); color: #111; border-color: var(--accent); font-weight: 600; }}
  .btn.primary {{ background: #238636; border-color: #2ea043; color: #fff; font-weight: 600; }}
  .btn.primary:hover {{ background: #2ea043; }}
  main {{ padding: 12px 20px 60px; }}
  table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
  th, td {{ border-bottom: 1px solid var(--border); padding: 10px 8px; vertical-align: top; text-align: left; font-size: 13px; word-break: break-word; }}
  th {{ color: var(--muted); font-weight: 600; font-size: 12px; background: var(--panel); position: sticky; top: 106px; z-index: 10; }}
  tr:hover {{ background: rgba(255,255,255,0.025); }}
  tr.flagged {{ background: rgba(255,107,107,0.09); }}
  .badge {{ display: inline-block; padding: 2px 6px; border-radius: 4px; font-size: 11px; font-weight: 600; margin-right: 4px; }}
  .tier-locked {{ background: rgba(88,166,255,0.18); color: var(--blue); }}
  .tier-tactical {{ background: rgba(245,197,66,0.18); color: var(--accent); }}
  .tier-creative {{ background: rgba(61,220,151,0.18); color: var(--green); }}
  .tier-nonverbal {{ background: rgba(188,140,255,0.18); color: var(--purple); }}
  .tag-pill {{ display: inline-block; background: #222938; color: #ffd479; border-radius: 4px; padding: 1px 6px; font-size: 11px; font-family: Consolas, monospace; margin-bottom: 4px; }}
  .subtext {{ color: var(--muted); font-size: 12px; margin-top: 3px; }}
  .dur {{ color: var(--muted); font-size: 11px; margin-top: 4px; }}
  audio {{ width: 100%; height: 32px; }}
  .pager {{ display: flex; gap: 10px; align-items: center; justify-content: center; margin-top: 16px; }}
  .toast {{ position: fixed; bottom: 20px; right: 20px; background: #1f2937; color: #fff; border: 1px solid var(--accent); padding: 10px 14px; border-radius: 8px; display: none; font-size: 13px; z-index: 99; }}
</style>
</head>
<body>
<header>
  <div class="top-row">
    <div>
      <h1>{html.escape(title)}</h1>
      <div class="meta">生成时间：{now_iso()} · 共 {len(records)} 条 · 原语音可用 {orig_found} 条 · 新语音可用 {new_found} 条</div>
    </div>
    <div style="display:flex;gap:8px;align-items:center;">
      <span id="flag-count" class="meta">已标记重抽：0 条</span>
      <button class="btn primary" id="copy-flags">复制重抽 ID 列表</button>
      <button class="btn" id="download-flags">下载 redraw_ids.json</button>
      <button class="btn" id="clear-flags">清空标记</button>
    </div>
  </div>
  <div class="controls">
    <input type="search" id="search" placeholder="搜索 audio_id / 英文 / 日文 / 情绪标签..." />
    <button class="btn active" data-tier="all">全部</button>
    <button class="btn" data-tier="locked">方位/距离/数字</button>
    <button class="btn" data-tier="tactical">战术报点</button>
    <button class="btn" data-tier="creative">人设创意</button>
    <button class="btn" data-tier="nonverbal">非语言/战吼</button>
    <button class="btn" data-tier="flagged">仅看已标记</button>
    <span id="shown-count" class="meta" style="margin-left:auto;"></span>
  </div>
</header>
<main>
  <table>
    <thead>
      <tr>
        <th style="width:68px;">标记 / #</th>
        <th style="width:23%;">原台词 (EN / 原JA)</th>
        <th style="width:21%;">原语音</th>
        <th style="width:26%;">新台词 (+ 标签)</th>
        <th style="width:21%;">新语音</th>
      </tr>
    </thead>
    <tbody id="tbody"></tbody>
  </table>
  <div class="pager">
    <button class="btn" id="prev-page">上一页</button>
    <span id="page-info" class="meta"></span>
    <button class="btn" id="next-page">下一页</button>
  </div>
</main>
<div class="toast" id="toast"></div>
<script>
const DATA = {data_json};
const PAGE_SIZE = 50;
let tierFilter = 'all';
let query = '';
let page = 1;
const STORAGE_KEY = 'hd2_review_flags_' + location.pathname;
const flagged = new Set(JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]'));

function saveFlags() {{
  localStorage.setItem(STORAGE_KEY, JSON.stringify([...flagged]));
  document.getElementById('flag-count').textContent = '已标记重抽：' + flagged.size + ' 条';
}}
function showToast(msg) {{
  const t = document.getElementById('toast');
  t.textContent = msg; t.style.display = 'block';
  setTimeout(() => t.style.display = 'none', 3000);
}}
function filtered() {{
  const q = query.trim().toLowerCase();
  return DATA.filter(r => {{
    if (tierFilter === 'flagged' && !flagged.has(r.audio_id)) return false;
    if (tierFilter !== 'all' && tierFilter !== 'flagged' && r.tier !== tierFilter) return false;
    if (!q) return true;
    return (r.audio_id + ' ' + r.english_text + ' ' + r.japanese_text + ' ' + r.new_text + ' ' + r.tags).toLowerCase().includes(q);
  }});
}}
function esc(s) {{
  return String(s || '').replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
}}
function render() {{
  const list = filtered();
  const totalPages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
  if (page > totalPages) page = totalPages;
  const slice = list.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  document.getElementById('shown-count').textContent = `匹配 ${{list.length}} / ${{DATA.length}} 条`;
  document.getElementById('page-info').textContent = `第 ${{page}} / ${{totalPages}} 页`;
  const tbody = document.getElementById('tbody');
  tbody.innerHTML = slice.map(r => {{
    const isFlag = flagged.has(r.audio_id);
    const origAudio = r.orig_url ? `<audio controls preload="none" src="${{esc(r.orig_url)}}"></audio>` : '<span class="subtext">（未缓存原版音频）</span>';
    const newAudio = r.new_url ? `<audio controls preload="none" src="${{esc(r.new_url)}}"></audio>` : '<span class="subtext">（尚未生成）</span>';
    return `<tr class="${{isFlag ? 'flagged' : ''}}" data-id="${{esc(r.audio_id)}}">
      <td>
        <label style="cursor:pointer;display:flex;align-items:center;gap:4px;">
          <input type="checkbox" class="flag-box" data-id="${{esc(r.audio_id)}}" ${{isFlag ? 'checked' : ''}} />
          <span>#${{r.idx}}</span>
        </label>
        <div class="subtext" style="font-size:10px;font-family:Consolas,monospace;">${{esc(r.audio_id)}}</div>
      </td>
      <td>
        <div><span class="badge tier-${{esc(r.tier)}}">${{esc(r.tier)}}</span></div>
        <div style="margin-top:4px;">${{esc(r.english_text)}}</div>
        ${{r.japanese_text ? `<div class="subtext">原JA: ${{esc(r.japanese_text)}}</div>` : ''}}
      </td>
      <td>${{origAudio}}<div class="dur">${{r.orig_ms != null ? '原时长: ' + r.orig_ms + ' ms' : ''}}</div></td>
      <td>
        ${{r.tags ? `<div class="tag-pill">${{esc(r.tags)}}</div>` : ''}}
        <div>${{esc(r.new_text)}}</div>
      </td>
      <td>${{newAudio}}<div class="dur">${{r.new_ms != null ? '新时长: ' + r.new_ms + ' ms' : ''}}</div></td>
    </tr>`;
  }}).join('');
  tbody.querySelectorAll('.flag-box').forEach(cb => {{
    cb.addEventListener('change', e => {{
      const id = e.target.dataset.id;
      if (e.target.checked) flagged.add(id); else flagged.delete(id);
      e.target.closest('tr').classList.toggle('flagged', e.target.checked);
      saveFlags();
    }});
  }});
}}
document.querySelectorAll('[data-tier]').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('[data-tier]').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    tierFilter = btn.dataset.tier;
    page = 1;
    render();
  }});
}});
document.getElementById('search').addEventListener('input', e => {{ query = e.target.value; page = 1; render(); }});
document.getElementById('prev-page').addEventListener('click', () => {{ if (page > 1) {{ page--; render(); window.scrollTo(0, 0); }} }});
document.getElementById('next-page').addEventListener('click', () => {{ page++; render(); window.scrollTo(0, 0); }});
document.getElementById('clear-flags').addEventListener('click', () => {{ flagged.clear(); saveFlags(); render(); showToast('已清空标记'); }});
document.getElementById('copy-flags').addEventListener('click', async () => {{
  const payload = JSON.stringify({{ bad_ids: [...flagged] }}, null, 2);
  await navigator.clipboard.writeText(payload);
  showToast('已复制 ' + flagged.size + ' 条 ID 到剪贴板');
}});
document.getElementById('download-flags').addEventListener('click', () => {{
  const blob = new Blob([JSON.stringify({{ bad_ids: [...flagged] }}, null, 2)], {{ type: 'application/json' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'redraw_ids.json';
  a.click();
}});
saveFlags();
render();
</script>
</body>
</html>
"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(page_html, encoding="utf-8")
    return {
        "html": str(out_html.resolve()),
        "total_rows": len(records),
        "original_audio_found": orig_found,
        "new_audio_found": new_found,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--new-audio-dir", required=True, type=Path)
    parser.add_argument("--original-audio-dir", type=Path, default=None)
    parser.add_argument("--role", default=None, help="Role key (e.g. helldiver, eagle1, democracy_officer)")
    parser.add_argument("--slot", default="English1")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--title", default="HD2AudioStudio 语音对比试听台")
    args = parser.parse_args()

    cfg = load_studio_config(args.config)
    orig_dir = args.original_audio_dir
    if orig_dir is None:
        base_orig = cfg.get("audio", {}).get("original_audio_dir")
        if base_orig:
            subdir = args.slot
            if args.role and args.role != "helldiver":
                rcfg = cfg.get("game", {}).get("roles", {}).get(args.role, {})
                subdir = rcfg.get("original_audio_subdir", args.role)
            cand = Path(base_orig) / subdir
            if cand.is_dir():
                orig_dir = cand

    res = build_review_page(
        manifest_csv=args.manifest,
        new_audio_dir=args.new_audio_dir,
        original_audio_dir=orig_dir,
        out_html=args.out,
        title=args.title,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
