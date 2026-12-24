# Drama 3 Emotion Tags & Line Design Guide

## Role-Aware Immersion Rule
- **Player Helldiver (`helldiver` / `squad_peer`)**: All player voice lines are **in-squad tactical communications** between 4 equal Helldivers fighting side by side.
  - **FORBIDDEN by default**: Addressing teammates with source-universe protagonist titles (`指挥官`/`指揮官`, `Honey`/`ハニー`, `提督`, `博士`/`ドクター`, `老师`/`先生`, `Master`/`マスター`, `制作人`/`プロデューサー`, `舰长`/`艦長`, `旅人`, `开拓者`), or referencing out-of-universe home bases/factions.
  - **ALLOWED ONLY IF** the user explicitly requests a specific title/easter egg during Step 1 confirmation.
  - **HOW TO PRESERVE PERSONA**: Channel the character through their **first-person pronoun, sentence endings, verbal tics, confidence/temperament, and emotional reactions**, while addressing allies as squadmates (`みんな`, `あんたたち`, `そっち`, `相棒`, `味方` / `大伙`, `各位`, `队友`, `搭档`).
- **NPC Roles (`mission_control`, `democracy_officer`, `eagle1`, `pelican1`, `buzzard1`, `ship_master`, `service_tech`)**:
  - These characters speak **to** the player Helldiver from orbital command, close air support, extraction shuttle, or the Super Destroyer bridge.
  - Always keep **Helldivers 2 universe terminology** intact (Super Earth, Super Destroyer, Helldivers, Terminids, Automatons, Cyborgs/Cyberstan, Illuminate, The Void/寂域, Stratagems, SEAF) and scrub out-of-universe source faction/base names.
  - Persona-fitting address terms toward the player (`绝地潜兵`/`潜兵`/`长官`/`ヘルダイバー`, or a role-appropriate form of address confirmed in Step 1) are encouraged so the NPC feels authentic.

## Drama 3 Delivery Tags
Fish Audio Drama 3 supports inline performance tags placed directly before the spoken text (e.g. `[shouting] 援護を頼む！`).

Recommended core tags for Helldivers 2 combat lines:
- **Combat / Intensity**: `[shouting]`, `[urgent]`, `[angry]`, `[determined]`, `[panicked]`
- **Pain / Physical**: `[in pain]`, `[screaming]`, `[panting]`, `[exhausted]`, `[groaning]`
- **Positive / Victory**: `[excited]`, `[happy]`, `[laughing]`, `[proud]`
- **Stealth / Calm / Tactical Readout**: `[calm, focused]`, `[serious]`, `[whispering]`, `[calm]`, `[sarcastic]`

### Best Practices
1. **Calibrate combat tags from real combat voice clips**: When a wiki page or multiple user clips are available, always listen to the character's actual combat/skill/low-HP lines before picking Drama 3 tags. Do not default to `[excited]` or `[shouting]` for soft-spoken/timid characters (prefer `[shy, determined]`, `[nervous, determined]`, etc.), and do not flatten expressive/shy combat lines with `[calm]`.
2. Keep tags concise (1–2 tags per line max). Overloading tags can cause Drama 3 to drift from the reference timbre.
2. **Short `locked` lines (numbers, directions, distances)**:
   - **Never** send bare unpunctuated nouns without tags — Drama 3 falls back into flat, robotic navigation-TTS prosody.
   - **Path A**: Always use `[calm, focused]` with a period (`東。`, `100メートル。`, `东。`, `100米。`) to match original game calm-but-alive tactical readouts.
   - **Path B**: Keep the wording strictly literal, but choose `locked_delivery` in `style_guide.md` according to the character's persona (e.g. `[calm, focused]` for composed/cheerful characters, `[cold, calm]` for aloof characters, `[determined]` for hot-blooded characters) while avoiding excessive shouting.
3. For `nonverbal` lines (e.g. `(Screaming)`, `(Panting)`, `(Maniacal laugh)`):
   - Pair the tag with a short, natural phonetic vocalization in the target language (e.g., `[screaming] ああああーっ！` or `[laughing, excited] あははははっ！`).
   - Avoid writing full prose sentences for pure pain/effort grunts.
4. For very short combat callouts (< 1.5s original duration), keep target text punchy. If a generated line consistently runs too long, pass `--fit-duration` on that specific `--only-id` redraw.

## 4-Tier Scripting Policy (Path B)
| Tier | Examples | Path B Rule |
|---|---|---|
| `locked` | `0 (Zero)`, `North`, `200 meters`, `Left` | Literal translation only; delivery tag follows `style_guide.md`'s `locked_delivery`. |
| `tactical` | `Reloading!`, `Calling in orbital strike!`, `Need stims!` | Preserve tactical meaning clearly; lightly flavor tone/catchphrases; squadmate address only. |
| `creative` | `For Super Earth!`, `How about a nice cup of Liber-tea!`, `Thank you!` | Full character persona rewrite matching `style_guide.md`, grounded in Helldivers 2 squad banter. |
| `nonverbal` | `(Screaming)`, `(Panting)`, `(Maniacal laugh)` | Short vocalization + Drama 3 delivery tag. |
