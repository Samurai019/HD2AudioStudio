# HD2AudioStudio — Helldivers 2 AI Agent Voice Mod Studio

一个面向《绝地潜兵 2》（Helldivers 2）的 **AI Agent Skill + 确定性音频生产工具箱**，支持 **8 大游戏角色（玩家潜兵 4 槽位 + 7 大 NPC/支援播报角色，共 2,427 条精校三语母表）**。  
你只需指定目标角色并提供一段参考音频（或任意角色 Wiki / 资料页链接），AI Agent 即可全权接管：**听音转写与人设校准 → 样片先行试听 → 全量台词创作（A 忠实直译 / B 人设重塑）→ 批量情绪 TTS 合成 → FFmpeg 规范化与自动坏片重抽 → Wwise 无头编码与 SHA-256 回读校验 → 生成即用 ZIP MOD 包与四栏对比试听网页**。

---

## 核心特性

- **Agent Skill 驱动**：开箱即用的 `.agents/skills/hd2-voice-studio/`，遵循 **Step 0 静默体检 → Step 1 首问选角色 + 一页确认单 → Step 3 按角色体量先跑 5–12 条样片 → Step 4 确认后再全量写作** 的防返工工作流。
- **支持全 8 大角色（共 2,427 条精校三语 + 实听情绪母表）**：
  - **玩家潜兵 (`helldiver`)**：内置 `English1`–`English4` 全部 4 个语音槽位（785 条，`data/master_catalog.csv`）。
  - **7 大 NPC / 支援角色 (`data/catalogs/*.csv`，共 1,642 条)**：全部基于最新游戏本体归档核对，结合中英 1:1 Wwise `hierarchy_id` 官方配音提取、全量实听校对三语及 Drama 3 情绪标签：
    - `mission_control`（任务播报，474 条）
    - `democracy_officer`（民主官任务内 + 舰桥合集，490 条，自动多 Archive 合并打成单一 `patch_0`）
    - `eagle1`（飞鹰一号，40 条）
    - `pelican1`（鹈鹕一号，22 条）
    - `buzzard1`（秃鹫一号重型轰炸机，151 条）
    - `ship_master`（舰长，328 条）
    - `service_tech`（维修技师，137 条）
  - **多角色 Mod 天然共存**：7 个 NPC 角色底层 Wwise SoundBank 完全独立、零重叠，通过 Mod 管理器（或 `.patch_0` / `.patch_1` 叠加）可同时生效互不冲突。
- **双台词路径 + 分角色防出戏规则**：
  - **路径 A（简化版）**：忠实套用《绝地潜兵 2》原版台词（原生支持日/中/英直出，其他语言可自动直译）。
  - **路径 B（人设重塑）**：融合角色性格与口癖；潜兵严格锁定数字/方位/距离与平级小队通讯，NPC 则按指挥/空袭/舰桥定位自然称呼潜兵并保持 HD2 世界观术语。
- **四栏试听对比网页**：自动生成本地 `review.html`（原台词 / 原语音 / 新台词 / 新语音并排点播 + 勾选导出重抽清单）。
- **游戏更新增量 Diff**：支持无头扫描最新游戏归档，自动比对新增/删除/变更的 `audio_id`。

---

## 依赖的第三方工具（安装 Skill 前请先准备）

本仓库仅包含工具箱源码、Skill 定义、Wwise 转换模板和三语母表，**不包含**游戏本体文件、第三方二进制程序或 TTS 模型权重。请按需安装以下工具，并将路径填入 `config/studio.json`：

### 1. 基础必需工具

| 工具 | 用途 | 官方下载地址 |
|---|---|---|
| **Python 3.10+** | 运行 `engine/` 工具箱与打包脚本 | https://www.python.org/downloads/ |
| **FFmpeg** | 音频转码（48 kHz 单声道 16-bit PCM）、增益/限幅与无线电滤镜 | https://ffmpeg.org/download.html <br>Windows 预编译：https://github.com/BtbN/FFmpeg-Builds/releases |
| **Audiokinetic Wwise** (`WwiseConsole.exe`) | 将 WAV 无头批量编码为游戏 `.wem` 格式 | https://www.audiokinetic.com/en/download/ |
| **vgmstream** (`vgmstream-cli.exe`) | （推荐）解码游戏原版 `.wem` 为 `.wav`，用于四栏试听网页对比原声 | https://github.com/vgmstream/vgmstream-releases/releases <br>源码仓库：https://github.com/vgmstream/vgmstream |
| **hd2-audio-modder** | 游戏归档解析与 Patch 写入后端（核心无头模块已内嵌于 `vendor/hd2_audio_modder/`） | https://github.com/RaidingForPants/hd2-audio-modder |

安装 Python 依赖（供内嵌的 `hd2_audio_modder` 使用）：
```powershell
pip install -r requirements.txt
```

### 2. 语音合成（TTS）服务（请自行配置）

本工作流**不强制绑定某一款 TTS 模型**，你可以在 `config/studio.json` 中自行配置本地或云端语音合成服务。  
**强烈建议使用支持情绪/语气控制的现代 TTS 模型**，因为《绝地潜兵 2》战场包含冷静报点、紧张换弹、受伤痛呼、狂笑与战吼等强烈情绪反差，普通无情绪 TTS 容易出现“导航合成音”感。

推荐方案：

| 方案 | 类型 | 特点 | 官方地址 |
|---|---|---|---|
| **Fish Audio Drama 3 + `audio.cpp`**（本仓库默认集成） | 本地部署（GGUF / CUDA） | 原生支持 `[shy, determined]`、`[calm, focused]`、`[shouting]`、`[in pain]` 等内联情绪标签与参考音频缓存，单卡 785 条约 15 分钟 | 推理引擎 `audio.cpp`：https://github.com/0xShug0/audio.cpp <br>Drama 3 模型：https://huggingface.co/fishaudio/drama-3 <br>Drama 3 GGUF：https://huggingface.co/Jmica/Drama-3-GGUF |
| **MiniMax TTS** | 云端 API | 音色克隆质量高、多语言自然、原生支持精细情绪与语速控制，无需高显存本地显卡 | 国际版平台：https://platform.minimax.io/ <br>中国大陆平台：https://platform.minimaxi.com/ |
| **其他自定义 TTS** | 本地 / 云端 | 如 Fish Speech / CosyVoice / GPT-SoVITS / ElevenLabs 等任何支持音色克隆与情绪控制的模型 | 只需按 `engine/drama3_tts.py` 的输入/输出接口（读 `manifest.csv` → 输出 `draft/<audio_id>.wav`）替换或封装适配器即可 |

---

## 快速安装与使用

### 1. 克隆仓库并配置本机路径
```powershell
git clone https://github.com/Samurai019/HD2AudioStudio.git
cd HD2AudioStudio
pip install -r requirements.txt
copy config\studio.example.json config\studio.json
```
编辑 `config/studio.json`，填入你本机的：
- `studio_root`（当前仓库路径）
- `audio.ffmpeg`（`ffmpeg.exe` 路径）
- `audio.vgmstream_cli`（可选，`vgmstream-cli.exe` 路径）
- `wwise.console_exe`（`WwiseConsole.exe` 路径）
- `game.data_dir`（Steam 下 `Helldivers 2/data` 目录）
- `tts.provider` 及你所选 TTS 服务（如 `drama3` 或 `minimax`）的连接配置

### 2. 安装 AI Agent Skill
将 `.agents/skills/hd2-voice-studio/` 复制到你的 Agent 全局 Skill 目录（例如 Antigravity 全局目录 `~/.gemini/config/skills/hd2-voice-studio/`），或者直接将本仓库目录作为工作区打开（Agent 会自动发现 `.agents/skills/hd2-voice-studio/SKILL.md`）。

### 3. 开始制作语音包
在对话中直接告诉 Agent：
- 「帮我用这段参考音频做个绝地潜兵2日语语音包」并附上音频文件；
- 或直接丢入任意角色 Wiki / 资料页链接：「使用 hd2-voice-studio，参考这个角色页做日语语音包 `<URL>`」。

Agent 会自动执行：
1. **Step 0**：静默体检本地环境，缺项会给出明确指引；
2. **Step 1**：首问确认目标角色（8 大角色任选其一），分析参考音频并输出一页确认单让你确认人设、A/B 路线、是否先试听样片及是否并行写台词；
3. **Step 3**：按角色体量先生成 5–12 条代表性样片和 `sample_review.html` 供你验收；
4. **Step 4–7**：确认满意后全量创作台词、批量生成、FFmpeg 规范化与自动坏片重抽、无头 Wwise 编码回读校验（民主官自动合并任务内+舰桥双归档为单补丁），交付最终 **ZIP MOD 包** 与完整四栏对比网页 **`review.html`**。

---

## 目录结构

```text
HD2AudioStudio/
├── .agents/skills/hd2-voice-studio/   # AI Agent Skill 定义与参考手册
├── config/
│   └── studio.example.json            # 本机工具、8 角色注册表与 TTS 配置模板
├── data/
│   ├── master_catalog.csv             # 785 条潜兵英/日/中三语母表（Voice 1-4）
│   ├── catalogs/                      # 7 个 NPC 角色精校三语 + 实听情绪母表（共 1,642 条）
│   └── templates/                     # Wwise AudioConversionTemplate 转换模板
├── engine/                            # 确定性 Python CLI 工具箱
│   ├── catalog.py                     # 角色母表加载、表格解析、游戏归档扫描与更新 Diff
│   ├── script_prep.py                 # 4 层分类、Path A 直出、Path B 批次导出/合并
│   ├── drama3_tts.py                  # Drama 3 (audio.cpp) 批量/并发/单条 TTS 适配器
│   ├── audio_qa.py                    # FFmpeg 48kHz 单声道规范化与自动物理质检
│   ├── packager.py                    # 无头 Wwise 编码、多归档合并打包、SHA-256 校验与 ZIP 打包
│   └── review_page.py                 # 四栏对比试听网页生成器
├── vendor/hd2_audio_modder/           # 内嵌的 hd2-audio-modder 核心无头模块
├── tests/                             # 单元测试
└── CHANGELOG.md                       # 版本更新日志
```

---

## 测试验证
```powershell
python -m unittest discover -s tests -v
```

## 声明与鸣谢
- **冻肉多语言语音 ID 转换表**：内置三语母表（`data/master_catalog.csv`）的语音 ID 映射与跨语言对齐基础源自 **All Language Helldiver Audio ID Transfer Stuff**（作者：[PomeloCatty](https://space.bilibili.com/13262520)（原名 Wuahdiaw，[Nexus Mods](https://next.nexusmods.com/profile/Wuahdiaw)）与 [AtrocityV](https://space.bilibili.com/13831171)，教程：[B站 BV1zcfVYdEWF](https://www.bilibili.com/video/BV1zcfVYdEWF) / [YouTube](https://youtu.be/s6TI8aZVcQc)）。原作者为纯爱发电制作，**严禁任何形式售卖，仅限 MOD 制作交流使用**。
- **社区音频归档标签表**：游戏音频归档 Hash 与语音槽位映射参考自 **Helldivers 2 Modding Community** 协作维护的 [Helldivers 2 Archive Labeling Spreadsheet](https://docs.google.com/spreadsheets/d/1oQys_OI5DWou4GeRE3mW56j7BIi4M7KftBIPAl1ULFw/edit)。
- **音频 MOD 开源后端与社区工具**：
  - [RaidingForPants/hd2-audio-modder](https://github.com/RaidingForPants/hd2-audio-modder)（游戏归档解析与 Patch 写入后端，详见 `vendor/hd2_audio_modder/UPSTREAM.md`）
  - [Dekr0/hd2_audio_db](https://github.com/Dekr0/hd2_audio_db)（社区音频源元数据与标签数据库）
  - [Alomare/Audiodiver](https://github.com/Alomare/Audiodiver)（社区开源音频浏览与 MOD 制作工具）
- **语音合成与音频处理工具链**：
  - [0xShug0/audio.cpp](https://github.com/0xShug0/audio.cpp)、[Fish Audio Drama 3](https://huggingface.co/fishaudio/drama-3) 与 [Jmica/Drama-3-GGUF](https://huggingface.co/Jmica/Drama-3-GGUF)
  - [FFmpeg](https://ffmpeg.org/)、[vgmstream](https://github.com/vgmstream/vgmstream) 与 [Audiokinetic Wwise](https://www.audiokinetic.com/)
- **合规声明**：本项目仅读取游戏归档、**绝不修改游戏原版文件**，且不包含任何游戏原版音频、受版权保护的角色参考音频或第三方模型权重。请遵守游戏 Mod 规范与所选语音素材/TTS 模型的使用许可。
