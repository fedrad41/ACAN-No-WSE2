# Aut Caesar Aut Nihil

![Aut Caesar Aut Nihil](https://raw.githubusercontent.com/buttersnew/aut_caesar_aut_nihil/main/website/acan_logo_gold.png)

**Aut Caesar Aut Nihil** (Latin for "Either Caesar or Nothing") is a comprehensive modification for Mount & Blade: Warband set in the Roman Empire as of 68 A.D. This mod offers a deeply immersive experience, allowing players to navigate the intricate political, economic, and military landscape of the era.

Empires, like humans, are born, grow, and eventually die. But their ideas can survive. This mod explores the enduring legacy of the Roman Empire, a testament to the heights of civilization, governance, and order that continues to echo through time.

---

## Table of Contents
- [About the Mod](#about-the-mod)
- [Warband 1.158 / No-WSE2 Edition](#warband-1158--no-wse2-edition)
- [Key Features](#key-features)
- [Installation](#installation)
- [Official Handbook](#official-handbook)
- [Official Website](#official-website)
- [Troubleshooting](#troubleshooting)
  - [Fix of females not taking damage in battles for Mac and Linux users](#fix-of-females-not-taking-damage-in-battles-for-mac-and-linux-users)
- [Credits](#credits)
- [For Developers](#for-developers)
  - [Repository Structure](#repository-structure)
  - [Build Process](#build-process)
  - [Typical Edit Cycle](#typical-edit-cycle)
  - [Continuous Integration (GitHub Actions)](#continuous-integration-github-actions)

---

## About the Mod

*Aut Caesar Aut Nihil* transforms the world of Calradia into the Roman Empire and its surrounding territories. Players can rise from a humble citizen to a powerful senator, a legionary commander, or even the Emperor himself. The mod focuses on historical detail and complex gameplay mechanics, offering a unique sandbox experience.

Engage in deep political intrigue within the Roman Senate, manage your own latifundia and estates, establish trade routes to India, and lead legions into battle with historical formations. The world is rich with unique quests, special locations, and hundreds of historical and original NPCs that bring the era to life.

## Warband 1.158 / No-WSE2 Edition

This repository (`ACAN-No-WSE2`) is a standalone port of *Aut Caesar Aut Nihil* (based on v1.0.1.13) that **removes all Warband Script Enhancer 2 (WSE2) dependencies** and **adapts the entire module system and BRF assets for vanilla Mount & Blade: Warband 1.158**:

*   **Zero WSE2 required:** Runs directly on standard Mount & Blade: Warband 1.158 without WSE2. WSE2 scripts, presentations, config templates, shader guards, and chariot engine hacks are cleanly removed.
*   **Full Olympic Games playable without WSE2:** Olympic Event #6 is converted into a playable 2-round **Hippodrome Grand Heat** horse race so all 7 Olympic events can be completed natively.
*   **Native BRF multimesh bare limbs, hands & cosmetic extras:** Because vanilla Warband 1.158 ignores post-1.161 `itp_force_show_*` flags and lacks `cur_item_add_mesh`, bare limbs, hands, and static cosmetic extras are baked natively into the mod's BRF multimeshes via [`tools/generate_1158_limbs_brf.py`](./tools/generate_1158_limbs_brf.py) (`+2,774` submeshes across 19 BRFs covering LOD0–LOD4 for 555 body armors with regional skin tones, 14 hand armors, and 63 veils/bracelets/capes; `itp_covers_legs` restored and dead `itp_force_show_*` flags removed).
*   **100% Warband 1.158 bytecode & gameplay compatibility:**
    *   All 885 post-1.158 operation calls (1.160–1.174 / VC) replaced, including compile-time generated `script_init_item_stats_1158`, fixed 1-arg `try_for_agents` AOE loops, vanilla `ti_on_agent_hit` triggers, and trimmed 3-arg `agent_set_scripted_destination` / 2-arg `agent_unequip_item` calls.
    *   **Custom Battle (`game_quick_start`)** initializes `script_init_item_stats_1158` and battle size defaults (`g_1158_battle_size = 100`, plus Langobard landing troop cap).
    *   **`tf_guarantee_polearm` 1.158 enforcement** via `script_init_troop_polearms_1158` and `ti_on_agent_spawn` across 151 polearm troops and 151 combat mission templates.
    *   **Instant `ti_on_switch_to_map` & save-load refresh:** Frame-1 `(0, ...)` world-map trigger handles immediate `stop_all_sounds`, `@vSeason` shader refresh, custom troop reload on save-load and customization UI exit, and map-return cleanup even while paused.
    *   **Battle AI & engine fixes:** Eliminated O(N²) battle lag in `store_battlegroup_data`, `shield_bash_ai_trigger`, and `jacobhinds_ranged_melee_morale_penalty`; fixed overcast/storm lighting thresholds, crouching headshot Z-offset, aging baldness, and slave/second-outfit face keys.
*   **Known vanilla 1.158 engine notes:** The 5 Viking Conquest leveling keys in `Aut_Caesar_Aut_Nihil/module.ini` (`skill_points_per_level`, etc.) are ignored by vanilla 1.158 (standard 1.158 leveling progression applies), and the post-1.158 `itp_disable_agent_sounds` flag on 6 wild-animal items is benignly ignored by 1.158 without affecting gameplay.
*   **Verified clean:** Compiles with W.R.E.C.K. with 0 errors and 0 warnings, with 0 WSE2 or post-1.158 opcodes across all 388,409 compiled operations and 108/108 verified BRF archives.

## Key Features

*   **Roman Government:** Experience a detailed simulation of the Roman government, including the roles of Emperor, Governors, Legates, and the Senate.
*   **Deep Economy:** Manage imperial and personal budgets, engage in trade with far-off lands like India, lend money, rule settlements, and build workshops or vast *latifundia* (estates).
*   **Extensive Factions:** Interact with dozens of Major, Minor, and Rebel factions, from the mighty Parthian Empire to the tribal kingdoms of Germania and Britannia.
*   **Religion and Piety:** Convert to Christianity, Judaism, or various pagan pantheons. Your piety and religious choices have a tangible impact on gameplay.
*   **Dozends of new Quests:** Embark on the Roman main story, a linked series of quests, or discover dozens of special and generic quests that offer unique challenges and rewards.
*   **Hundreds of named NPCs:** Meet hundreds of unique, named NPCs, including historical figures, companions, faction leaders, and special characters who drive the narrative.
*   **Advanced Battle Mechanics:** Command your troops using formations like the *Shield Wall* and *Wedge*. Experience morale shocks, pre-battle actions, and challenging multi-ladder, multi-directional sieges.
*   **Special Locations:** Discover and explore dozens of unique locations, including Rome, Alexandria, the Pyramids, the Valley of the Kings, and hidden sacred places.

## Installation

*   **Clean install:**
    1. Download the latest `Aut_Caesar_Aut_Nihil-1.158-NoWSE2.zip` archive from this repository's **[GitHub Releases](https://github.com/fedrad41/ACAN-No-WSE2/releases)** page.
    2. Extract the `Aut_Caesar_Aut_Nihil` folder into your Mount & Blade: Warband 1.158 `Modules` directory (e.g., `MountBlade Warband/Modules/`).
*   **Updating from `v1.0.1.13-warband1158-nowse2`:**
    1. Download the compact `Aut_Caesar_Aut_Nihil-1.158-NoWSE2-Hotfix.zip` archive instead of re-downloading the full mod.
    2. Extract it into `MountBlade Warband/Modules/` and overwrite existing files when prompted.
*   Launch vanilla Mount & Blade: Warband 1.158 (no WSE2 needed) and select **Aut Caesar Aut Nihil** from the module dropdown menu.

## Official Handbook

For a complete and detailed guide to every feature in the mod, please refer to the **[Official Handbook](./handbook/aut_ceasar_aut_nihil_handbook.pdf)**. This document covers everything from game concepts and politics to a full list of quests and special NPCs.

## Official Website

The official website of [Aut Caesar Aut Nihil](https://buttersnew.github.io/aut_caesar_aut_nihil/) contains the download links of the latest stable release and the latest development release. it is hosted with github-pages.

This issue occurs because the Mac and Linux versions of the *Mount & Blade: Warband* engine fail to read custom skeleton hitbox data from a mod’s local folder. Instead, the engine defaults to the native game's hitboxes. Because the female characters in this mod use a custom skeleton, they end up with no registered hitboxes and become completely invincible.

To resolve this, the custom `skeleton_bodies.xml` file from the mod must be manually copied into the main game's root data folder.

---

## Troubleshooting

### Fix of females not taking damage in battles for Mac and Linux users

Reason: Warband engine on Mac and Linux does not read custom skeleton hitbox data from a mod's local folder. Instead, it defaults to the native game's hitboxes. Because the female characters in this mod use a custom skeleton, they end up with no registered hitboxes and become completely invincible.

**Step 1: Locate your Warband Installation Directory**
Open your file manager or terminal to find the main *Mount & Blade: Warband* game folder:

*   **macOS (Steam Default Path):**
    `~/Library/Application Support/Steam/steamapps/common/MountBlade Warband/`
    *(Note: The `Library` folder is hidden by default. In Finder, click **Go** in the top menu bar, hold the **Option (⌥)** key, and click **Library** when it appears).*
*   **Linux (Steam Default Path):**
    `~/.local/share/Steam/steamapps/common/MountBlade Warband/`

**Step 2: Back up the Original Game File**
1. Inside the main `MountBlade Warband/` folder, open the **`Data`** folder (this is the base game’s data folder, not the mod's).
2. Locate the file named **`skeleton_bodies.xml`**.
3. Rename it to `skeleton_bodies_backup.xml` so you have a backup of the vanilla file.

**Step 3: Copy the Mod's Custom File**
1. Navigate back to your main game folder, and go to **`Modules/Aut_Caesar_Aut_Nihil/Data/`**.
2. Locate and **copy** the **`skeleton_bodies.xml`** file inside this folder.

**Step 4: Overwrite the Main Game File**
1. Go back to the base game's **`Data`** folder (`MountBlade Warband/Data/`).
2. **Paste** the copied `skeleton_bodies.xml` into this folder.

Once this file is in place in the main game's `Data` folder, the engine will correctly load the custom skeleton hitboxes, and female characters will take damage normally in battles.

---

## Credits

### Contributors
A huge thank you to everyone who has contributed to the development of *Aut Caesar Aut Nihil*:

*   **@lilibyiumb:** 2D art and textures
*   **@migdeu19:** Models, Research, Historical Advice
*   **@wlodoviecus:** Scenes, Research, Historical Advice
*   **@oliver:** Models, Scenes, Support
*   **@ali04681:** Writing
*   **@odysseus** Faces, Writing
*   **@Northwind:** Writing
*   **@swissgoblin:** Sounds and Writting
*   **@minuucios:** Models, Textures
*   **@possiblyyourgrandpa:** Sounds (Voice Orders)
*   **@rafa666:** Scenes, Models
*   **@Arzelle:** Models
*   **@Dmitry1945:** Scenes
*   **@mamonexus:** Textures
*   **@tocan:** Coding
*   **@frankbourne:** Testing
*   **@BanDHMO:** Writing (Quests, Events)
*   **@adriankowaty:** Writing, Support
*   **@federicomancinelli:** Quest Writing, Support
*   And to **everybody** who ever wrote a meaningful bug report!

### Inspiration & Acknowledgements
We stand on the shoulders of giants. Special thanks to the creators of these mods for their inspiration and resources:

*   [457AD Last year of the Western Empire](https://www.moddb.com/mods/457ad)
*   [ANCESTORS 2112BC](https://www.moddb.com/mods/time-of-new-chances-ancestors-2112-bc-bronze-age-mod)
*   [Bellum Imperii](https://www.moddb.com/mods/bellum-imperii)
*   [Imperial Rome](https://forums.taleworlds.com/index.php/topic,333982.0.html)
*   [Mount and Gladius](https://www.moddb.com/mods/mount-and-gladius)
*   [Romae Bellum](https://forums.taleworlds.com/index.php/board,318.0.html)
*   [Rome at War](https://forums.taleworlds.com/index.php/board,307.0.html)
*   [Brytenwalda](https://forums.taleworlds.com/index.php/board,189.0.html)
*   [Diplomacy](https://forums.taleworlds.com/index.php/board,176.0.html)

### Open Source Projects (OSP) & Assets
This mod utilizes various Open Source Projects and assets from the community:

*   **Polished Landscapes** ([Link](https://forums.taleworlds.com/index.php?topic=122423.0))
*   **Gold and Iron Mines** ([Link](https://forums.taleworlds.com/index.php/topic,322815.0.html))
*   **rubik's worldmap** ([Link](https://forums.taleworlds.com/index.php/topic,251355.0.html))
*   **Native Scene Replacement** ([Link](https://forums.taleworlds.com/index.php/topic,320580.0.html))
*   **9 Timurid Yurts** ([Link](https://forums.taleworlds.com/index.php/topic,379895.0.html))
*   **Crusaders Way to Expiation** ([Link](https://forums.taleworlds.com/index.php/topic,337081.0.html))
*   **AlphaDelta's Ancient warriors pack**
*   **Ambient Soundtrack Warband**
*   **Map Icons Pack**
*   **I want to eat food**
*   **ULTIMATE COMBAT OSP**
*   **Grandmasters Shaders** (Basic Seasons & Wind effects)
*   **Spec life 0.8**
*   **Stylize HUD mini-interface** by FALX
*   **box prop** by Red_Serf
*   **Roman Models Extravaganza 1.0.9** ([Link](https://steamcommunity.com/sharedfiles/filedetails/?id=1506238217&searchtext=models))

---

## For Developers

This section provides guidance for developers and contributors working on the repository. The mod is built using [W.R.E.C.K version 1.14](https://forums.taleworlds.com/index.php?threads/warband-refined-enhanced-compiler-kit-v1-0-0-mar-01-2015.325102/post-9791153), a Python-based enhancement of the native module system.

### Repository Structure

The repository is organized into several key directories:
-   `Aut_Caesar_Aut_Nihil/`: Contains the compiled module data and game assets (text files, textures, shaders, music, etc.). This is the output folder for the compiler.
-   `module_system/`: The heart of the mod's development. It contains the Python 3-compatible compiler scripts (`compile.py`, `compiler.py`), data definitions (`module_*.py`), and constants (`header_*.py`).
-   `tools/`: Build and asset utilities, including `generate_1158_limbs_brf.py` for injecting native Warband 1.158 BRF multimesh bare limbs, hands, and cosmetic extras.
-   `handbook/`: Source for the official handbook PDF.
-   `data_sourcefiles/`: Definitions for flora and skyboxes.
-   `website/`: Source code for the official mod website.

### Build Process

**Environment Requirements:**
*   **Python 3.x:** The module system is compatible with Python 3. A modern version (3.8+) is recommended.
*   **fxc.exe:** On Windows, the DirectX HLSL compiler (`fxc.exe`) is required for compiling shaders. It is part of the Windows SDK. Ensure it is available in your system's PATH.

**Compiling the mod**
*   **Compile Module (Linux / macOS / cross-platform Python 3):**
    ```sh
    cd module_system && python3 compile.py tag nested_loops bw time
    ```
    Output is written directly to `../Aut_Caesar_Aut_Nihil/` (configured via `module_system/module_info.py`).
*   **Compile Module (Windows batch script):**
    ```sh
    module_system\compile.bat
    ```
*   **Compile Shaders:** To compile shaders, navigate to the module directory and run the script:
    ```sh
    cd Aut_Caesar_Aut_Nihil
    compile_fx.bat
    ```

### Typical Edit Cycle

1.  **Edit Data:** Modify the Python files in `module_system/` (e.g., `module_items.py`, `module_dialogs.py`).
2.  **Compile Module:** Run `cd module_system && python3 compile.py tag nested_loops bw time` (or `module_system\compile.bat` on Windows) to export your changes into the text files in `Aut_Caesar_Aut_Nihil/`.
3.  **Fix Errors:** Address any errors reported by the compiler. The output often provides helpful hints about file names and line numbers for issues like missing commas or parentheses.
4.  **Compile Shaders (if needed):** If you've edited `mb_src.fx`, run `Aut_Caesar_Aut_Nihil\compile_fx.bat`.
5.  **Test:** Launch the mod in Warband to test your changes.

### Deployment (GitHub Actions)

This repository uses GitHub Actions to automate releases and website deployment.

*   **`create-pre-release.yml`:**
    *   **Trigger:** Pushing a change to `version.txt` on the `develop` branch.
    *   **Action:** Automatically creates a zipped archive of the `Aut_Caesar_Aut_Nihil` folder, drafts a new pre-release on GitHub, and uploads the mod zip and the handbook PDF as assets.

*   **`create-release.yml`:**
    *   **Trigger:** Pushing a change to `version.txt` on the `main` branch.
    *   **Action:** Automatically creates a zipped archive of the `Aut_Caesar_Aut_Nihil` folder, drafts a new stable release on GitHub, and uploads the mod zip and the handbook PDF as assets.

*   **`static.yml`:**
    *   **Trigger:** A push to the `website/` directory, the completion of the `create-release`/`create-pre-release` workflow, or manual dispatch.
    *   **Action:** Deploys the `website/` folder to GitHub Pages. It dynamically generates download links on the website based on the latest GitHub releases (one for pre-releases, one for stable releases).
