# Changelog

All notable changes to **HD2AudioStudio** are documented in this file.

---

## [2.0.0] - 2026-12-24

### Added — Multi-Role Expansion (1 → 8 Roles, 2,427 Total Lines)
Expanded HD2AudioStudio from player Helldiver voices only to a full **8-role character & NPC voice mod production studio**, adding **7 new NPC/support roles (1,642 lines)** alongside the existing 4 Helldiver player slots (785 lines):

- **7 New Proofread Trilingual & Real-Audio-Audited Master Catalogs** (`data/catalogs/*.csv`):
  - `mission_control.csv` — **任务播报 (Mission Control)**：474 条（含 37 条最新游戏新增语音）
  - `democracy_officer.csv` — **民主官 (Democracy Officer，任务内外合集)**：490 条（任务内 226 条 + 舰桥上 264 条，含 102 条新增语音）
  - `eagle1.csv` — **飞鹰一号 (Eagle-1)**：40 条
  - `pelican1.csv` — **鹈鹕一号 (Pelican-1)**：22 条
  - `buzzard1.csv` — **秃鹫一号重型轰炸机 (Buzzard-1 Heavy Bomber)**：151 条（直接从最新游戏归档独立 SoundBank `12396883406893113404` 挖掘并全量补录）
  - `ship_master.csv` — **舰长 (Ship Master)**：328 条（含 95 条新增语音）
  - `service_tech.csv` — **维修技师 (Ship Service Technician)**：137 条（含 59 条新增语音）
- **Catalog Quality & Localization**:
  - Verified every single `audio_id` against local Helldivers 2 game archives (`7c221cf5b12213ac` & `5ab4204a4e0ccbe8`), removing 125 obsolete entries from legacy community tables and adding all 293 + 151 (Buzzard-1) newly added in-game lines.
  - Paired all 1,642 English NPC lines 1:1 with official in-game Chinese dub audio (`2898104813c03bda` & `928226dec7541759`) via Wwise `hierarchy_id`, transcribed via CUDA `faster-whisper`, and proofread alongside full English audio listening.
  - Added natural role-matched Japanese translations and real-audio-verified Fish Audio Drama 3 emotion tags (`default_tags` + `emotion_hint`) for all 1,642 NPC lines.
  - Pre-cached original English WAVs under `data/original_audio/<role>/` for instant side-by-side auditioning in `review.html`.

### Added — Engine & Configuration
- **Role Registry (`config/studio.json` & `config/studio.example.json`)**: Added `game.roles` defining catalog paths, target archives, Wwise SoundBank IDs, `comms_style`, and role-sized `audition_count` for all 8 roles while keeping `game.slots` (`English1`–`English4`) 100% backwards-compatible.
- **Multi-Archive Single-Patch Packaging (`engine/packager.py`, `engine/common.py`)**:
  - Added `resolve_role_config` / `resolve_role_archives` and `--role` CLI support to `packager.py preflight` and `packager.py pack`.
  - Upgraded `build_patch` to load multiple game archives into a single `hd2_audio_modder` session and emit one unified, SHA-256-verified `9ba626afa44a3aa3.patch_0` + `.stream` ZIP (used by `democracy_officer` across `7c221cf5b12213ac` + `5ab4204a4e0ccbe8`).
  - Verified that all 7 NPC roles occupy completely disjoint Wwise SoundBanks & Streams, allowing independent role mods to coexist cleanly via `.patch_0` / `.patch_1` stacking.
- **Catalog, Script Prep, TTS & Review Page (`engine/catalog.py`, `engine/script_prep.py`, `engine/drama3_tts.py`, `engine/review_page.py`)**:
  - Added `--role` to `catalog.py init-project`, `list-roles` command, and `archive_id` tracking through `catalog.csv` and `manifest.csv`.
  - Added `--concurrency` option to `drama3_tts.py generate` for parallel TTS request dispatch.
  - Added `--role` to `review_page.py` to auto-resolve per-role original audio directories.

### Changed — Agent Skill (`hd2-voice-studio`)
- Updated `.agents/skills/hd2-voice-studio/SKILL.md` and `references/drama3-tags.md`:
  - **First-Question Role Selection**: Step 1 now asks which of the 8 roles to produce first (if unspecified) and routes automatically to that role's master catalog and archive(s).
  - **Adaptive Workflow by Role Size**: Small roles (`pelican1` 22 / `eagle1` 40 / `service_tech` 137 / `buzzard1` 151) use 5–8 audition lines and 1–2 direct batches; large roles (`ship_master` 328 / `mission_control` 474 / `democracy_officer` 490 / `helldiver` 785) keep 10–12 audition lines and optional parallel subagents.
  - **Role-Aware Immersion Rules**: Preserved strict peer-to-peer squad comms rules for `helldiver`, while allowing natural Helldiver-directed address terms for command/air-support/bridge NPCs.

---

## [1.0.0] - 2026-12-23

### Added
- Initial release of **HD2AudioStudio** AI Agent Skill (`hd2-voice-studio`) and deterministic Python production toolbox (`engine/`).
- Proofread 785-line trilingual master catalog (`data/master_catalog.csv`) covering all 4 Helldiver player voice slots (`English1`–`English4`).
- End-to-end pipeline: Drama 3 (`audio.cpp`) TTS generation, FFmpeg QA & normalization, `vgmstream-cli` original audio extraction, headless Wwise + `hd2_audio_modder` `.patch_0`/`.stream` ZIP packaging with SHA-256 verification, and 4-column interactive HTML review page (`review.html`).
- Acknowledgments for community spreadsheets and audio modding tools.

### Changed
- Raised default audio normalization gain from `-11.0 dB` to `-8.0 dB`.
- Removed `--radio-fx` prompt in Skill Step 1 since Helldivers 2 applies in-game radio filtering automatically.
