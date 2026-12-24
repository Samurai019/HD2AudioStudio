"""Unit & local integration tests for HD2AudioStudio engine."""
from __future__ import annotations

import http.server
import io
import json
import math
import struct
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STUDIO_ROOT / "engine"))

import audio_qa
import catalog
import common
import drama3_tts
import packager
import script_prep


def make_sine_wav_bytes(duration_ms: int = 800, freq: float = 440.0, amp: float = 0.5, sr: int = 48000) -> bytes:
    n_frames = int(sr * duration_ms / 1000)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_frames):
            val = int(max(-1.0, min(1.0, amp * math.sin(2.0 * math.pi * freq * i / sr))) * 32767)
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


class TestScriptPrep(unittest.TestCase):
    def test_4_tier_classification(self) -> None:
        self.assertEqual(script_prep.classify_line("0 (Zero)", "")[0], "locked")
        self.assertEqual(script_prep.classify_line("Northeast", "")[0], "locked")
        self.assertEqual(script_prep.classify_line("200 meters", "")[0], "locked")
        self.assertEqual(script_prep.classify_line("(Screaming)", "Screaming")[0], "nonverbal")
        self.assertEqual(script_prep.classify_line("Ugh!", "Pain")[0], "nonverbal")
        self.assertEqual(script_prep.classify_line("Reloading! Last mag!", "Urgent")[0], "tactical")
        self.assertEqual(script_prep.classify_line("How about a nice cup of Liber-tea!", "Excited")[0], "creative")

    def test_hint_to_drama3_tags(self) -> None:
        self.assertEqual(script_prep.hint_to_drama3_tags("Shouting, Urgent"), "[shouting] [urgent]")
        self.assertEqual(script_prep.compose_tts_input("いくぞ！", "[shouting]"), "[shouting] いくぞ！")

    def test_workbook_parse_and_classify_real(self) -> None:
        cfg = common.load_studio_config()
        xlsx = Path(cfg["catalog"]["workbook_xlsx"])
        if not xlsx.is_file():
            self.skipTest("Workbook not present")
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp = Path(tmp_str)
            cat_csv = tmp / "catalog.csv"
            rep = catalog.parse_workbook(xlsx=xlsx, out_csv=cat_csv, slot="English1")
            self.assertGreater(rep["ready_rows"], 700)
            cls_rep = script_prep.cmd_classify(cat_csv, tmp / "classify.json")
            self.assertEqual(cls_rep["total_rows"], rep["total_rows"])
            self.assertGreater(cls_rep["tiers"].get("locked", 0), 10)
            self.assertGreater(cls_rep["tiers"].get("tactical", 0), 50)
            self.assertGreater(cls_rep["tiers"].get("creative", 0), 50)

            manifest = tmp / "manifest.csv"
            pa = script_prep.cmd_apply_path_a(catalog_csv=cat_csv, out_manifest=manifest, target_lang="ja", use_tags=True)
            self.assertEqual(pa["count"], rep["ready_rows"])
            smp = script_prep.cmd_select_sample(manifest, tmp / "sample.json", count=12)
            self.assertEqual(smp["count"], 12)

            # Test Path B batch export & merge roundtrip
            exp = script_prep.cmd_export_batches(catalog_csv=cat_csv, out_dir=tmp / "in", target_lang="zh", path_mode="B", batch_size=200)
            self.assertGreaterEqual(exp["batch_count"], 4)
            (tmp / "out").mkdir()
            for bf in sorted((tmp / "in").glob("*.json")):
                data = common.load_json(bf)
                out_items = [{"audio_id": it["audio_id"], "text": "测试台词", "drama3_tags": it["suggested_tags"]} for it in data["items"]]
                common.write_json(tmp / "out" / bf.name, {"items": out_items})
            mrg = script_prep.cmd_merge_batches(
                catalog_csv=cat_csv,
                batches_out_dir=tmp / "out",
                out_manifest=tmp / "manifest_zh.csv",
                target_lang="zh",
                report_path=tmp / "merge.json",
            )
            self.assertEqual(len(mrg["missing_ids"]), 0)
            self.assertEqual(mrg["merged_rows"], rep["ready_rows"])


class TestDrama3AndQA(unittest.TestCase):
    def test_mock_drama3_and_qa_loop(self) -> None:
        good_wav = make_sine_wav_bytes(duration_ms=900, amp=0.5)
        silent_wav = make_sine_wav_bytes(duration_ms=900, amp=0.0)
        calls: list[dict] = []

        class MockHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                calls.append(body)
                wav_data = silent_wav if "SILENT_LINE" in body.get("input", "") else good_wav
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(wav_data)))
                self.end_headers()
                self.wfile.write(wav_data)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            cfg = common.load_studio_config()
            cfg["drama3"]["server_url"] = f"http://127.0.0.1:{port}"
            with tempfile.TemporaryDirectory() as tmp_str:
                tmp = Path(tmp_str)
                ref_wav = tmp / "ref.wav"
                ref_wav.write_bytes(good_wav)
                manifest = tmp / "manifest.csv"
                common.write_csv_rows(
                    manifest,
                    script_prep.MANIFEST_FIELDS,
                    [
                        {"line_id": "l1", "audio_id": "1001", "slot": "English1", "tier": "tactical", "subtype": "callout", "english_text": "Reloading!", "japanese_text": "リロード中！", "text": "リロード中！", "drama3_tags": "[urgent]", "tts_input": "[urgent] リロード中！", "original_duration_ms": "900", "status": "ready", "notes": ""},
                        {"line_id": "l2", "audio_id": "1002", "slot": "English1", "tier": "creative", "subtype": "personality", "english_text": "Test", "japanese_text": "SILENT_LINE", "text": "SILENT_LINE", "drama3_tags": "", "tts_input": "SILENT_LINE", "original_duration_ms": "900", "status": "ready", "notes": ""},
                    ],
                )
                rep = drama3_tts.run_batch(
                    cfg=cfg,
                    manifest_csv=manifest,
                    reference_audio=ref_wav,
                    reference_text="参考文本",
                    output_dir=tmp / "draft",
                    report_path=tmp / "tts.json",
                    only_ids=[],
                    ids_file=None,
                    limit=0,
                    overwrite=False,
                    seed=42,
                    temperature=None,
                    top_p=None,
                    max_tokens=None,
                    fit_duration=False,
                    retries=0,
                    dry_run=False,
                    auto_start_server=False,
                    timeout=30,
                )
                self.assertEqual(rep["generated"], 2)
                self.assertEqual(rep["failed"], 0)
                self.assertEqual(len(calls), 2)

                norm = audio_qa.cmd_normalize(
                    cfg=cfg,
                    manifest_csv=manifest,
                    input_dir=tmp / "draft",
                    output_dir=tmp / "audio",
                    gain_db=-12.0,
                    loudnorm_lufs=None,
                    radio_fx=False,
                    only_ids=[],
                    ids_file=None,
                    dry_run=False,
                )
                self.assertEqual(norm["processed"], 2)

                qa = audio_qa.cmd_inspect(
                    cfg=cfg,
                    manifest_csv=manifest,
                    audio_dir=tmp / "audio",
                    report_path=tmp / "qa.json",
                    bad_ids_out=tmp / "bad_ids.json",
                    min_duration_ms=150,
                    max_duration_ms=12000,
                    silence_peak_dbfs=-45.0,
                    max_duration_ratio=2.5,
                )
                self.assertTrue(qa["pack_ready"])
                self.assertEqual(qa["bad_ids"], ["1002"])
        finally:
            server.shutdown()
            server.server_close()


class TestPackagerPreflight(unittest.TestCase):
    def test_preflight_real_environment(self) -> None:
        cfg = common.load_studio_config()
        arch = common.resolve_archive_path(cfg, "English1")
        a, w, t = packager.preflight(
            arch,
            Path(cfg["wwise"]["console_exe"]),
            Path(cfg["wwise"]["template_wproj"]),
        )
        self.assertTrue(a.is_file())
        self.assertTrue(w.is_file())
        self.assertTrue(t.is_file())

    def test_multi_archive_role_preflight(self) -> None:
        cfg = common.load_studio_config()
        archs = common.resolve_role_archives(cfg, role="democracy_officer")
        self.assertEqual(len(archs), 2)
        a_list, w, t = packager.preflight(
            archs,
            Path(cfg["wwise"]["console_exe"]),
            Path(cfg["wwise"]["template_wproj"]),
        )
        self.assertEqual(len(a_list), 2)
        self.assertTrue(all(a.is_file() for a in a_list))


class TestMultiRoleCatalogs(unittest.TestCase):
    def test_all_8_role_catalogs_valid(self) -> None:
        cfg = common.load_studio_config()
        roles = cfg.get("game", {}).get("roles", {})
        self.assertEqual(
            set(roles.keys()),
            {
                "helldiver",
                "mission_control",
                "democracy_officer",
                "eagle1",
                "pelican1",
                "buzzard1",
                "ship_master",
                "service_tech",
            },
        )
        for rkey, rcfg in roles.items():
            cpath = Path(rcfg["catalog_csv"])
            self.assertTrue(cpath.is_file(), f"Missing catalog for {rkey}: {cpath}")
            _, rows = common.read_csv_rows(cpath)
            self.assertGreater(len(rows), 0)
            for r in rows:
                self.assertTrue((r.get("english_text") or "").strip(), f"Empty EN in {rkey}")
                self.assertTrue((r.get("japanese_text") or "").strip(), f"Empty JA in {rkey}")
                self.assertTrue((r.get("chinese_text") or "").strip(), f"Empty ZH in {rkey}")
                self.assertTrue((r.get("default_tags") or "").strip(), f"Empty tags in {rkey}")
                if rkey != "helldiver":
                    self.assertTrue((r.get("audio_id") or "").strip(), f"Empty audio_id in {rkey}")
                    self.assertTrue((r.get("archive_id") or "").strip(), f"Empty archive_id in {rkey}")

    def test_build_catalog_from_npc_master(self) -> None:
        cfg = common.load_studio_config()
        do_csv = Path(cfg["game"]["roles"]["democracy_officer"]["catalog_csv"])
        with tempfile.TemporaryDirectory() as tmp_str:
            out_csv = Path(tmp_str) / "catalog.csv"
            rep = catalog.build_catalog_from_master(
                master_csv=do_csv,
                out_csv=out_csv,
                slot="democracy_officer",
                role="democracy_officer",
            )
            self.assertEqual(rep["ready_rows"], 490)
            _, rows = common.read_csv_rows(out_csv)
            archives = {r["archive_id"] for r in rows}
            self.assertEqual(archives, {"7c221cf5b12213ac", "5ab4204a4e0ccbe8"})


if __name__ == "__main__":
    unittest.main()
