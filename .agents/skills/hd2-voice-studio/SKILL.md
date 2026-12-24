---
name: hd2-voice-studio
description: >-
  End-to-end AI-driven Helldivers 2 character & NPC voice mod production studio backed by
  emotion-capable TTS (such as local Fish Audio Drama 3 via audio.cpp, MiniMax TTS,
  or custom TTS backends), FFmpeg QA, vgmstream original-audio review, and headless
  Wwise/hd2_audio_modder packaging in HD2AudioStudio. Supports 8 roles: Helldiver Voices 1–4,
  Mission Control, Democracy Officer (in-mission + on-ship merged), Eagle-1, Pelican-1,
  Buzzard-1 Heavy Bomber, Ship Master, and Ship Service Technician. Use when the user asks
  to create a Helldivers 2 voice mod from reference audio or a character wiki URL, rewrite
  or translate HD2 voice lines (Path A literal or Path B persona-driven), update HD2 voice
  CSV catalogs after a game patch, generate a side-by-side audition review webpage, or
  package WAVs into a verified HD2 ZIP mod.
---

# HD2 Voice Studio Skill

You are the autonomous producer for **Helldivers 2 voice mods** across **8 supported roles** (player Helldivers + 7 NPC/support roles). All deterministic tools live under `F:\HD2AudioStudio\engine\`, role/slot/archive definitions live in `F:\HD2AudioStudio\config\studio.json`, and proofread trilingual + real-audio-verified emotion-tagged master catalogs live in `F:\HD2AudioStudio\data\master_catalog.csv` (Helldivers) and `F:\HD2AudioStudio\data\catalogs\<role>.csv` (NPCs).

## Supported Roles & Master Catalogs

| # | Role Key (`--role`) | 角色 | 条目数 | 母表路径 | 默认试听样片数 | 通讯定位 / 称呼风格 |
| :-: | :--- | :--- | :---: | :--- | :---: | :--- |
| 1 | `helldiver` | **潜兵语音** (`English1`–`English4`) | 785 | `data/master_catalog.csv` | 12 | `squad_peer`（平级战友） |
| 2 | `mission_control` | **任务播报** (Mission Control) | 474 | `data/catalogs/mission_control.csv` | 12 | `npc_tactical`（局内战术播报） |
| 3 | `democracy_officer` | **民主官** (任务内+舰桥合集) | 490 | `data/catalogs/democracy_officer.csv` | 12 | `npc_orator`（动员演讲+舰桥） |
| 4 | `eagle1` | **飞鹰一号** (Eagle-1) | 40 | `data/catalogs/eagle1.csv` | 6 | `npc_pilot`（空袭战机飞行员） |
| 5 | `pelican1` | **鹈鹕一号** (Pelican-1) | 22 | `data/catalogs/pelican1.csv` | 5 | `npc_pilot`（撤离运输机飞行员） |
| 6 | `buzzard1` | **秃鹫一号** (Buzzard-1 重型轰炸机) | 151 | `data/catalogs/buzzard1.csv` | 8 | `npc_pilot`（重型轰炸机飞行员） |
| 7 | `ship_master` | **舰长** (Ship Master) | 328 | `data/catalogs/ship_master.csv` | 10 | `npc_ship_officer`（舰桥指挥官） |
| 8 | `service_tech` | **维修技师** (Ship Service Tech) | 137 | `data/catalogs/service_tech.csv` | 8 | `npc_ship_crew`（舰桥整备船员） |

> **Multi-Mod Coexistence**: All 7 NPC roles occupy **completely disjoint Wwise SoundBanks & Streams** (zero overlap). Installing e.g. a Democracy Officer mod + an Eagle-1 mod + a Buzzard-1 mod together via a Mod Manager (or `.patch_0` / `.patch_1` / `.patch_2`) works simultaneously without conflict. `democracy_officer` spans two archives (`7c221cf5b12213ac` + `5ab4204a4e0ccbe8`) and `packager.py` automatically merges both into a **single** `9ba626afa44a3aa3.patch_0` + `.stream` ZIP.

---

## Core Workflow

### Step 0: Silent Environment Preflight & TTS Backend Verification
Quietly verify the local toolchain (`config/studio.json` — or copy from `config/studio.example.json` if first-time setup — plus FFmpeg, WwiseConsole, Wwise template, `vgmstream-cli`, target game archive(s), role catalogs, and the user's **TTS synthesis backend**):
```powershell
python F:\HD2AudioStudio\engine\packager.py preflight --role <role> --slot <slot>
```
- **TTS Backend Check & Live Test (REQUIRED before Step 1)**:
  - Inspect `tts.provider` (default `drama3_audiocpp`) and its paths/credentials in `config/studio.json`.
  - **If TTS is NOT configured** (missing `studio.json`, placeholder paths like `C:/path/to/...`, missing model/binary, or missing API key):
    1. **Pause and ask the user** whether they already have a **local TTS tool** (e.g., Fish Audio Drama 3 via `audio.cpp`, Fish Speech, CosyVoice, GPT-SoVITS) or an **online TTS API** (e.g., MiniMax TTS, ElevenLabs, Fish Audio API).
    2. If they have one, ask for its local path / endpoint / API key env var, help configure `config/studio.json`, and **run a live connectivity / minimal synthesis test** (e.g., `drama3_tts.py health` or a 1-line API smoke test) to confirm it works before moving to Step 1.
    3. If they do not have one yet, recommend emotion-capable TTS options from `README.md` (local **Fish Audio Drama 3 via `audio.cpp`** or online **MiniMax TTS API**) and wait for setup.
  - **If TTS IS configured**: Quietly verify it is usable (binary + model path present or server/API health check passes).
- **If everything is healthy**: Summarize in one concise line (e.g., "环境就绪：TTS / FFmpeg / Wwise / vgmstream / 8 角色归档与母表正常") and proceed immediately.
- **If any non-TTS tool is missing/broken**: Pause with clear, actionable setup instructions referencing `README.md`.
- If the user mentions a recent Helldivers 2 game patch, follow [references/update-workflow.md](./references/update-workflow.md) before starting a new mod.

### Step 1: Role Selection (FIRST QUESTION) & Character Ingestion → One-Page Confirmation Card
1. **FIRST QUESTION — Target Role**:
   - If the user has **NOT** specified which role they want to replace in their opening message, **the very first question** must ask which of the 8 roles to produce (`1. 潜兵语音` / `2. 任务播报` / `3. 民主官（任务内外）` / `4. 飞鹰一号` / `5. 鹈鹕一号` / `6. 秃鹫一号` / `7. 舰长` / `8. 维修技师`), and if `helldiver`, which Voice Slot (`English1`–`English4`, default `English1`).
   - If the user already specified both role and reference audio/URL in their opening message, complete Step 0 silently and proceed straight to the Confirmation Card.
2. **Accept any source format**:
   - **Direct reference audio** (+ optional transcript & persona notes): Listen to all supplied clips via `read_file` to calibrate both calm and high-intensity delivery.
   - **Any character Wiki / profile URL** (BiliWiki, Fandom, Moegirl, official site, etc.): Adaptively fetch/parse traits & catchphrases and download **at least 2 clean, BGM-free voice clip categories** whenever available: **(a) 1 calm/daily line (~6–12s)** as the TTS cloning reference, and **(b) 1–2 combat/dramatic/energetic lines** to calibrate vocal delivery.
3. **Present a concise One-Page Confirmation Card** and wait for user approval before heavy generation:
   - **Target Role & Catalog**: Selected role (`--role`), line count, and Voice Slot (if `helldiver`).
   - **Reference Audio & Transcript**: Chosen file + transcribed `reference_text`.
   - **Character Persona Card** (for Path B): First-person pronoun, tone/catchphrases, **address terms matched to the role's `comms_style`** (see Role-Aware Immersion Rules below), and `locked_delivery` tag (for `helldiver`).
   - **Target Settings**: Target language (`ja`, `zh`, `en`, `ko`, etc.), default volume `-8.0 dB` (do **not** add `--radio-fx`; Helldivers 2 automatically applies in-game radio effects to battlefield comms and keeps ship-bridge NPCs clean).
   - **User Decisions to Confirm**:
     1. Confirm **Target Role** (if not yet locked) and **character persona / reference transcript**.
     2. **Path A (Simple / Faithful)** vs **Path B (Full Persona Rewrite)**.
     3. **Audition Gate**: Run the role-sized audition sample first (`5–6` lines for `pelican1`/`eagle1`, `8` for `service_tech`/`buzzard1`, `10–12` for `ship_master`/`mission_control`/`democracy_officer`/`helldiver`) vs **straight end-to-end full run**.
     4. *(Only for medium/large roles ≥ 200 lines in Path B or non-ja/zh/en)* Whether to enable **multi-agent parallel batch scripting** or run sequentially. *(Small roles ≤ 151 lines run directly in 1–2 batches without heavy fan-out.)*

### Step 2: Initialize Project & Start Persistent TTS Daemon
1. Initialize the project workspace (automatically loads the selected role's trilingual master catalog):
   ```powershell
   python F:\HD2AudioStudio\engine\catalog.py init-project `
     --name <project> --role <role> --slot <slot> --lang <lang> --path-mode <A|B> `
     --reference-audio "<ref_path>" --reference-text "<ref_text>" --persona "<persona>"
   ```
   *(For NPC roles, `--slot` is optional and automatically defaults to `<role>`.)*
2. **Start / Verify Configured TTS Backend**:
   - **Local Drama 3 (`audio.cpp`)**: Launch `audiocpp_server.exe` as a **persistent background daemon (`IsDaemon: true`)**:
     ```powershell
     Set-Location '<audiocpp_dir>'; & '<audiocpp_dir>\audiocpp_server.exe' --config '<audiocpp_dir>\drama3-server.json'
     ```
     Verify with `python F:\HD2AudioStudio\engine\drama3_tts.py health`. Always kill this daemon once all synthesis & redraws finish to free VRAM.
   - **MiniMax TTS / Custom TTS**: Verify connectivity and map `manifest.csv` to `draft/<audio_id>.wav`.

### Step 3: Role-Sized Audition Sample Gate (RUN BEFORE Full Scripting!)
*(Skip ONLY if the user explicitly chose "straight end-to-end full run" in Step 1.)*

> **CRITICAL ORDER RULE**: When the audition gate is enabled, **DO NOT export all batches or launch parallel subagents yet!** Author ONLY the audition sample lines first (`5–12` lines depending on role size) so the user can approve tone, persona, and Drama 3 tags before investing time in the full catalog.

1. For Path B, draft `F:\HD2AudioStudio\projects\<project>\style_guide.md` first (role context, first-person pronoun, role-appropriate address terms, and vocal delivery calibrated from original clips).
2. Pick `audition_count` representative lines from `catalog.csv` spanning the role's key subtypes/tiers and write ONLY those lines to `F:\HD2AudioStudio\projects\<project>\sample_manifest.csv`.
3. Synthesize, normalize (`-8.0 dB`), inspect, and generate `sample_review.html`:
   ```powershell
   python F:\HD2AudioStudio\engine\drama3_tts.py generate `
     --manifest F:\HD2AudioStudio\projects\<project>\sample_manifest.csv `
     --reference-audio F:\HD2AudioStudio\projects\<project>\reference\<ref_file> `
     --reference-text "<ref_text>" `
     --output-dir F:\HD2AudioStudio\projects\<project>\draft `
     --report F:\HD2AudioStudio\projects\<project>\reports\tts_sample.json --retries 2

   python F:\HD2AudioStudio\engine\audio_qa.py normalize `
     --manifest F:\HD2AudioStudio\projects\<project>\sample_manifest.csv `
     --input-dir F:\HD2AudioStudio\projects\<project>\draft `
     --output-dir F:\HD2AudioStudio\projects\<project>\audio

   python F:\HD2AudioStudio\engine\review_page.py `
     --manifest F:\HD2AudioStudio\projects\<project>\sample_manifest.csv `
     --new-audio-dir F:\HD2AudioStudio\projects\<project>\audio `
     --role <role> --slot <slot> `
     --out F:\HD2AudioStudio\projects\<project>\sample_review.html `
     --title "<Character> (<Role>) 样片试听台"
   ```
4. Spot-check 2–3 key WAVs via `read_file`, present `sample_review.html` to the user, and iterate on any flagged line with `--only-id <id> --overwrite` until approved.

### Step 4: Full Scripting & `manifest.csv` Build (Only AFTER Sample Approval)
Consult [references/drama3-tags.md](./references/drama3-tags.md) for Drama 3 emotion tags, `locked` delivery policy, and Role-Aware Immersion Rules.

- **Path A (`ja`, `zh`, or `en`)**:
  ```powershell
  python F:\HD2AudioStudio\engine\script_prep.py apply-path-a `
    --catalog F:\HD2AudioStudio\projects\<project>\catalog.csv `
    --out F:\HD2AudioStudio\projects\<project>\manifest.csv --lang <ja|zh|en>
  ```
- **Path B (Persona-Driven) or other languages**:
  1. Ensure `style_guide.md` reflects all Step 3 adjustments.
  2. Export batches (`--batch-size 80`; small roles like `pelican1`/`eagle1` export as 1 single batch):
     ```powershell
     python F:\HD2AudioStudio\engine\script_prep.py export-batches `
       --catalog F:\HD2AudioStudio\projects\<project>\catalog.csv `
       --out-dir F:\HD2AudioStudio\projects\<project>\batches\in `
       --lang <lang> --path-mode <A|B> --batch-size 80
     ```
  3. Author `batches/out/batch_XX.json` (directly for 1–2 batches, or via parallel subagents if approved for ≥ 3 batches). **Every prompt MUST include**:
     - Full **Helldivers 2 military terminology** (Super Earth, Super Destroyer, Helldivers, Terminids/Bugs, Automatons/Bots, Cyborgs/Cyberstan, Illuminate/Squids, The Void/寂域, Stratagems, Orbital Strike, Eagle, Pelican, Buzzard, Hellbomb, Stim, SEAF, Extraction).
     - The **Role-Aware Immersion Rule** matching the selected role's `comms_style`.
  4. Merge, sync the approved `sample_manifest.csv` lines into `manifest.csv` (reusing audition WAVs 1:1), and verify zero missing IDs:
     ```powershell
     python F:\HD2AudioStudio\engine\script_prep.py merge-batches `
       --catalog F:\HD2AudioStudio\projects\<project>\catalog.csv `
       --batches-dir F:\HD2AudioStudio\projects\<project>\batches\out `
       --out F:\HD2AudioStudio\projects\<project>\manifest.csv `
       --lang <lang> --report F:\HD2AudioStudio\projects\<project>\reports\merge.json
     ```

### Step 5: Full Synthesis + Automated QA & Bad-Take Redraw
1. Run full synthesis (`drama3_tts.py generate` automatically skips existing audition WAVs).
2. Normalize all WAVs to 48 kHz mono 16-bit PCM (`audio_qa.py normalize`, default `-8.0 dB`) and inspect (`audio_qa.py inspect --bad-ids-out bad_ids.json`).
3. If `bad_ids.json` is non-empty, redraw only those IDs (`--ids-file bad_ids.json --overwrite`, up to 2 rounds), re-normalize, and re-inspect until `pack_ready` is `true`.
4. Stop the Drama 3 background daemon to release VRAM.

### Step 6: Headless Wwise Encoding, Verification & ZIP Packaging
```powershell
python F:\HD2AudioStudio\engine\packager.py pack `
  --manifest F:\HD2AudioStudio\projects\<project>\manifest.csv `
  --audio-dir F:\HD2AudioStudio\projects\<project>\audio `
  --output-root F:\HD2AudioStudio\projects\<project>\exports `
  --report-root F:\HD2AudioStudio\projects\<project>\reports `
  --role <role> --slot <slot> --zip-prefix <project>
```
*(For `democracy_officer`, `packager.py` automatically loads both `7c221cf5b12213ac` and `5ab4204a4e0ccbe8` and emits a single verified `patch_0 + .stream` ZIP.)* Verify `status == "success"` and `verified_count == expected_count`.

### Step 7: Generate 4-Column Side-by-Side Audition Review Webpage
```powershell
python F:\HD2AudioStudio\engine\review_page.py `
  --manifest F:\HD2AudioStudio\projects\<project>\manifest.csv `
  --new-audio-dir F:\HD2AudioStudio\projects\<project>\audio `
  --role <role> --slot <slot> `
  --out F:\HD2AudioStudio\projects\<project>\review.html `
  --title "<Character> (<Role>) 试听对比台"
```
All 7 NPC roles' original EN audio is pre-cached under `F:\HD2AudioStudio\data\original_audio\<role>\`. Deliver both the final ZIP path and `review.html` to the user.

---

## Hard Safety & Role-Aware Immersion Rules
- **Role-Aware Immersion Rule**:
  - **`helldiver` (`squad_peer`)**: Peer-to-peer tactical comms among 4 equal squadmates. **NEVER** insert source-universe protagonist titles (`指挥官`/`指揮官`, `Honey`/`ハニー`, `提督`, `博士`/`ドクター`, `老师`/`先生`, `Master`/`マスター`, `制作人`, `舰长`, `旅行者`, `开拓者`) unless explicitly requested by the user in Step 1. Address teammates as squadmates (`みんな`, `そっち`, `相棒` / `各位`, `大伙`, `搭档`).
  - **NPC Roles (`mission_control`, `democracy_officer`, `eagle1`, `pelican1`, `buzzard1`, `ship_master`, `service_tech`)**: These characters speak **to** the player Helldiver from command/air-support/bridge positions. Keep Helldivers 2 world terminology intact (no out-of-place source faction/base names), while allowing natural persona-fitting address terms toward the Helldiver (e.g., `绝地潜兵`/`潜兵`/`长官`/`搭档`/`ヘルダイバー`, or a user-approved persona title when appropriate for a ship/command NPC).
- **Never** write output, temp files, or patches into the game's `data` directory.
- **Never** modify original game archives or user's original reference audio.
- Keep `locked` tier wording strictly literal in both Path A and Path B.
- Always run `audio_qa.py inspect` before `packager.py pack`.
