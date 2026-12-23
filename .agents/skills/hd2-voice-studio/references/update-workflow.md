# Game Update & Voice CSV Refresh Workflow

When Helldivers 2 updates and adds/changes voice lines, run this workflow to refresh your catalog without regenerating unchanged audio.

## Step 1: Diff Latest Game Archive Against Baseline
```powershell
python F:\HD2AudioStudio\engine\catalog.py diff-archive `
  --slot English1 `
  --catalog F:\HD2AudioStudio\projects\<project>\catalog.csv `
  --report F:\HD2AudioStudio\projects\<project>\reports\archive_diff.json
```
Inspect `archive_diff.json`:
- `added_vs_baseline`: Brand-new `audio_id`s added by the game patch.
- `removed_vs_baseline`: `audio_id`s removed from the game archive.
- `changed_vs_baseline`: Existing `audio_id`s whose original game audio bytes changed.
- `unmapped_in_catalog`: `audio_id`s present in the game archive but missing from your `catalog.csv`.

## Step 2A: If a New Community Workbook (.xlsx) Is Available
1. Copy the new `.xlsx` into `F:\HD2AudioStudio\data\workbook\` and update `catalog.workbook_xlsx` in `config/studio.json`.
2. Re-run `catalog.py parse-workbook` and `script_prep.py classify`.
3. Only generate scripts and TTS for the newly added/changed IDs (`drama3_tts.py generate` skips existing WAVs in `draft/` automatically unless `--overwrite` is passed).

## Step 2B: If No New Workbook Exists Yet (Self-Service ASR Fallback)
1. Extract the unmapped/new original game audio IDs:
   ```powershell
   python F:\HD2AudioStudio\engine\catalog.py extract-audio `
     --slot English1 `
     --ids <id1> <id2> ... `
     --out-dir F:\HD2AudioStudio\projects\<project>\reports\new_game_audio
   ```
2. Listen to each extracted `.wav` using `read_file` (built-in Agent ASR) to transcribe the English source line and delivery emotion.
3. Append the new rows to `catalog.csv`, classify them, author the target-language lines, and run `drama3_tts.py generate --only-id ...` to synthesize only the new lines.

## Step 3: Save New Baseline Snapshot
Once verified, update the baseline snapshot so future diffs start from this game version:
```powershell
python F:\HD2AudioStudio\engine\catalog.py scan-archive `
  --slot English1 `
  --out F:\HD2AudioStudio\data\baselines\English1_76b0a0e66d61aa15.json
```
