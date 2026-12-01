#!/usr/bin/env python3
"""
Native Warband 1.158 BRF Multimesh Limb & Accessory Injector for Aut Caesar Aut Nihil (ACAN).

Root cause fixed:
  Warband 1.158 ignores post-1.161/VC item flags (itp_force_show_body,
  itp_force_show_left_hand, itp_force_show_right_hand) and lacks cur_item_add_mesh.
  Whenever body armor or hand armor is equipped on real Warband 1.158, the engine
  unconditionally hides malebody_u/femalebody_u and m_handL/m_handR.

This script clones exact binary mesh payloads (zero floating-point re-encoding) from
ACAN's own BRFs (roman_script.brf, new_bodies.brf, mod_celtic_armor.brf,
roman_civilian_clothes.brf) as static multimesh submeshes (<base>.<N> and
<base>.lod<L>.<N> for every existing LOD level L) onto:
  - All 555 body armors (548 unique base meshes) with regional skin-tone matching
  - All 14 active hand armors (28 L/R base meshes)
  - All 12 female veils/shawls (hair_1)
  - All 22 noble dresses/togas (braclets_2)
  - All 29 non-conflicting cape items (deterministic cape + fibula where applicable)

Modes:
  --inplace   (default) Inject submeshes directly into the 19 target BRFs in
              Aut_Caesar_Aut_Nihil/Resource/ (same-BRF grouping, zero cross-BRF
              engine risk, preserves trailing non-mesh sections verbatim).
              100% idempotent via post-name payload SHA-256 fingerprinting.
  --separate  Write standalone acan_1158_limbs_{male,female,extras}.brf files.
  --validate  Run strict binary validation across all 108 BRFs.
  --dry-run   Report planned injections and byte deltas without modifying files.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import struct
import sys
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

# ---------------------------------------------------------------------------
# Constants & Allowed Target BRFs
# ---------------------------------------------------------------------------

DEFAULT_RESOURCE_DIR = os.path.join("Aut_Caesar_Aut_Nihil", "Resource")
DEFAULT_MODULE_INI = os.path.join("Aut_Caesar_Aut_Nihil", "module.ini")

ALLOWED_TARGET_BRFS = frozenset({
    # 17 body armor BRFs (also contain veils/shawls, bracelets, capes, and 2 hand armors)
    "gladiator.brf",
    "legendery_armors.brf",
    "mod_celtic_armor.brf",
    "mod_dacian_armor.brf",
    "mod_dresses.brf",
    "mod_eastern_armor.brf",
    "mod_germanic_armors.brf",
    "mod_hellenic_items.brf",
    "mod_other_armor.brf",
    "mod_sarmatian_armor.brf",
    "native_arabian_stuff.brf",
    "native_armors.brf",
    "native_dress.brf",
    "new_special_content.brf",
    "roman_civilian_clothes.brf",
    "roman_legions_armor.brf",
    "roman_legions_armor_2.brf",
    # 2 dedicated hand armor BRFs
    "gauntlets_new.brf",
    "mod_instruments.brf",
})

SOURCE_BRFS = (
    "roman_script.brf",
    "new_bodies.brf",
    "mod_celtic_armor.brf",
    "roman_civilian_clothes.brf",
)

# 14 active hand-armor items -> (item_id, left_mesh, right_mesh)
# Note on hand material:
#   m_handL/m_handR are unrigged (nskin == 0) with vertex-anim frames [10, 20].
#   Per Aut_Caesar_Aut_Nihil/mb_src.fx:
#     - skin_mesh uses standart_shader_skin_bump_nospec (use_skinning = true),
#       which runs skinning_deform() with zero blend weights on nskin == 0 meshes,
#       collapsing vertices to (0,0,0).
#     - skin uses faceshader_high_specular (vs_main_standart_face_mod: vObjectPos = vPosition,
#       UNSKINNED) with dA=dB=man_body8, bump=spec=body_normalmap, and m_handL/R has
#       vVertexColor=0xffffffff, so skin renders cleanly on unrigged hand-armor submeshes.
HAND_ARMOR_ITEMS: List[Tuple[str, str, str]] = [
    ("leather_gloves", "glovevambrace_set1_L", "glovevambrace_set1_R"),
    ("gauntles_1", "scale_gauntlets_a_L", "scale_gauntlets_a_R"),
    ("gauntles_2", "scale_gauntlets_b_L", "scale_gauntlets_b_R"),
    ("ring_1", "ring_L", "ring_R"),
    ("ring_2", "ring1_L", "ring1_R"),
    ("ring_3", "ring2_L", "ring2_R"),
    ("lyre", "dedal_liraL", "dedal_liraR"),
    ("lute", "dedal_lutniaL", "dedal_lutniaR"),
    ("flute", "flute_hand_L", "flute_hand_R"),
    ("lyre_rich", "lyre_neroL", "lyre_neroR"),
    ("dedal_kufel", "dedal_kufelL", "dedal_kufelR"),
    ("pickaxe_work", "pickaxe_work2_L", "pickaxe_work2_R"),
    ("guard_hasta", "guard_hasta_L", "guard_hasta_R"),
    ("guard_scutum", "guard_scutum_L", "guard_scutum_R"),
]

# 12 female veils/shawls -> hair_1 (all rigged nskin=2..9 in mod_dresses.brf; hair_1 is nskin=2)
VEIL_HAIR_ITEMS: List[Tuple[str, str]] = [
    ("new_sarranid_head_cloth", "new_tulbent"),
    ("new_sarranid_head_cloth_2", "new_tulbent_2"),
    ("new_sarranid_head_cloth_3", "new_tulbent_3"),
    ("sarranid_head_cloth", "tulbent"),
    ("sarranid_head_cloth_b", "tulbent_b"),
    ("sarranid_head_cloth_c", "tulbent_blue"),
    ("sarranid_head_cloth_d", "tulbent_red"),
    ("roman_noble_shawl_1", "roman_noble_shawl_1"),
    ("roman_noble_shawl_2", "roman_noble_shawl_2"),
    ("roman_noble_shawl_3", "roman_noble_shawl_3"),
    ("roman_noble_shawl_4", "roman_noble_shawl_4"),
    ("roman_noble_shawl_5", "roman_noble_shawl_5"),
]

# 22 noble dresses/togas -> braclets_2 (rigged nskin=4 in roman_script.brf)
BRACELET_ITEMS: List[Tuple[str, str]] = [
    ("bride_dress", "bride_dress"),
    ("female_slave1", "slave_roba"),
    ("female_slave2", "slave_roba1"),
    ("female_slave3", "slave_roba2"),
    ("female_slave4", "slave_roba3"),
    ("roman_femal_rich1_new", "new_dress_noble_1"),
    ("roman_femal_rich2_new", "new_dress_noble_2"),
    ("roman_femal_rich3_new", "new_dress_noble_3"),
    ("roman_female_augusta", "new_dress_augusta"),
    ("roman_female_augusta_2", "new_dress_augusta_3"),
    ("roman_noble_dress_1", "roman_noble_dress_pink"),
    ("roman_noble_dress_2", "roman_noble_dress_blue"),
    ("roman_noble_dress_3", "roman_noble_dress_yellow"),
    ("roman_noble_dress_4", "roman_noble_dress_green"),
    ("roman_noble_dress_5", "roman_noble_dress_red"),
    ("roman_noble_dress_6", "roman_noble_dress_blue2"),
    ("roman_noble_dress_7", "roman_noble_dress_pink2"),
    ("roman_noble_dress_7_fat", "roman_noble_dress_pink2_fat"),
    ("roman_toga", "cavalry_toga"),
    ("roman_toga_2", "cavalry_toga_2"),
    ("roman_toga_3", "cavalry_toga_3"),
    ("seiden_dress", "new_dress_augusta_2"),
]

# 29 non-conflicting cape items -> (item_id, base_mesh, [cape/fibula source meshes])
# Excludes the 7 shared noble cape items (celtic_light_noble_1..4, dacian_noble1..3)
# whose base meshes are shared with capeless items.
CAPE_ITEMS: List[Tuple[str, str, List[str]]] = [
    ("celtic_light1", "ad_longsleeveshirt_celtic_01", ["celt_cape_3"]),
    ("celtic_light2", "ad_longsleeveshirt_celtic_02", ["celt_cape_1"]),
    ("celtic_light4", "ad_longsleeveshirt_celtic_04", ["celt_cape_4"]),
    ("celtic_light5", "ad_longsleeveshirt_celtic_05", ["celt_cape_2"]),
    ("celts_painted2", "war_paintus", ["celt_cape_1"]),
    ("celts_painted3", "war_paintus_3", ["celt_cape_2"]),
    ("celts_painted4", "war_paintus_4", ["celt_cape_3"]),
    ("celts_painted6", "war_paintus_8", ["celt_cape_4"]),
    ("celts_painted7", "war_paintus_10", ["celt_cape_3"]),
    ("celts_painted9", "2celtbody", ["celt_cape_2"]),
    ("celts_painted10", "3celtbody", ["celt_cape_1"]),
    ("dacian_light9", "dac_tunic2", ["celt_cape_4"]),
    ("dacian_light10", "dac_tunic3", ["celt_cape_1"]),
    ("dacian_light11", "dac_tunic4", ["celt_cape_2"]),
    ("dacian_light12", "dac_tunic5", ["celt_cape_3"]),
    ("germanic_noble_tunic_1", "germanic_noble_tunic_1", ["celt_cape_noble_4"]),
    ("germanic_noble_tunic_2", "germanic_noble_tunic_2", ["celt_cape_noble_3"]),
    ("germanic_noble_tunic_3", "germanic_noble_tunic_3", ["celt_cape_noble_2"]),
    ("germanic_noble_tunic_4", "germanic_noble_tunic_4", ["celt_cape_noble_1"]),
    ("bosporan_light1", "bosphoran_tunic_1", ["a_greek_cape_white_2", "o_greek_fibule_2"]),
    ("bosporan_light2", "bosphoran_tunic_2", ["a_greek_cape_red_2", "o_greek_fibule_2"]),
    ("bosporan_light3", "bosphoran_tunic_3", ["a_greek_cape_blue_2", "o_greek_fibule_2"]),
    ("bosporan_mail_1", "bosphoran_mail_1", ["a_greek_cape_red_2", "o_greek_fibule_2"]),
    ("bosporan_mail_2", "bosphoran_mail_2", ["a_greek_cape_purple_2", "o_greek_fibule_2"]),
    ("bosporan_mail_3", "bosphoran_mail_3", ["a_greek_cape_red_2", "o_greek_fibule_2"]),
    ("indian_pants", "indian_tunic", ["a_greek_cape_white_2", "o_greek_fibule_2"]),
    ("indian_pants_1", "indian_tunic_blue", ["a_greek_cape_blue_2", "o_greek_fibule_2"]),
    ("indian_pants_2", "indian_tunic_red", ["a_greek_cape_red_2", "o_greek_fibule_2"]),
    ("roman_poor3", "toga_2", ["a_greek_cape_brown_2", "o_greek_fibule_2"]),
]

# Auto-verified deterministic mapping extracted from ACAN commit 3ed34f3
# 555 body armor items -> 548 unique base meshes
BODY_ARMOR_ITEMS = [
    ('arena_armor_red', 'gladiator6'),
    ('arena_armor_blue', 'gladiator'),
    ('arena_armor_green', 'gladiator1'),
    ('arena_armor_yellow', 'gladiator7'),
    ('aquilifer_legion_squamata_1', 'aquilifer_legion_squamata_1'),
    ('aquilifer_legion_squamata_2', 'aquilifer_legion_squamata_2'),
    ('aquilifer_praetorian_squamata_1', 'aquilifer_praetorian_squamata_1'),
    ('cenutrio_legion_squamata_1', 'cenutrio_legion_squamata_1'),
    ('cenutrio_legion_squamata_2', 'cenutrio_legion_squamata_2'),
    ('cenutrio_legion_squamata_3', 'cenutrio_legion_squamata_3'),
    ('cenutrio_legion_squamata_4', 'cenutrio_legion_squamata_4'),
    ('centurio_legion_hamata_1', 'centurio_legion_hamata_1'),
    ('centurio_legion_hamata_2', 'centurio_legion_hamata_2'),
    ('cenutrio_legion_hamata_3', 'cenutrio_legion_hamata_3'),
    ('cenutrio_legion_hamata_4', 'cenutrio_legion_hamata_4'),
    ('centurio_praetorian_squamata_1', 'centurio_praetorian_squamata_1'),
    ('centurio_praetorian_squamata_2', 'centurio_praetorian_squamata_2'),
    ('cenutrio_aux_squamata_1', 'cenutrio_aux_squamata_1'),
    ('cenutrio_aux_hamata_1', 'cenutrio_aux_hamata_1'),
    ('legion_hamata_1', 'legion_hamata_1'),
    ('legion_hamata_10', 'legion_hamata_10'),
    ('legion_hamata_11', 'legion_hamata_11'),
    ('legion_hamata_13', 'legion_hamata_13'),
    ('legion_hamata_14', 'legion_hamata_14'),
    ('legion_hamata_15', 'legion_hamata_15'),
    ('legion_hamata_16', 'legion_hamata_16'),
    ('legion_hamata_2', 'legion_hamata_2'),
    ('legion_hamata_3', 'legion_hamata_3'),
    ('legion_hamata_4', 'legion_hamata_4'),
    ('legion_hamata_5', 'legion_hamata_5'),
    ('legion_hamata_6', 'legion_hamata_6'),
    ('legion_hamata_7', 'legion_hamata_7'),
    ('legion_hamata_8', 'legion_hamata_8'),
    ('legion_hamata_9', 'legion_hamata_9'),
    ('auxilia_cavalry_hamata_1', 'auxilia_cavalry_hamata_1'),
    ('auxilia_cavalry_hamata_2', 'auxilia_cavalry_hamata_2'),
    ('auxilia_hamata_east_1', 'auxilia_hamata_east_1'),
    ('auxilia_hamata_east_2', 'auxilia_hamata_east_2'),
    ('legion_hamata_cape_pants_long_3', 'legion_hamata_cape_pants_long_3'),
    ('legion_hamata_cape_pants_long_4', 'legion_hamata_cape_pants_long_4'),
    ('legion_hamata_cape_1', 'legion_hamata_cape_1'),
    ('legion_hamata_cape_2', 'legion_hamata_cape_2'),
    ('legion_hamata_cape_3', 'legion_hamata_cape_3'),
    ('legion_hamata_cape_4', 'legion_hamata_cape_4'),
    ('legion_hamata_cape_5', 'legion_hamata_cape_5'),
    ('legion_hamata_cape_6', 'legion_hamata_cape_6'),
    ('legion_hamata_cape_7', 'legion_hamata_cape_7'),
    ('legion_hamata_cape_8', 'legion_hamata_cape_8'),
    ('praetorian_hamata_1', 'praetorian_hamata_1'),
    ('praetorian_hamata_2', 'praetorian_hamata_2'),
    ('praetorian_hamata_3', 'praetorian_hamata_3'),
    ('praetorian_hamata_4', 'praetorian_hamata_4'),
    ('legion_segmentata_1', 'legion_segmentata_1'),
    ('legion_segmentata_2', 'legion_segmentata_2'),
    ('legion_segmentata_3', 'legion_segmentata_3'),
    ('legion_segmentata_4', 'legion_segmentata_4'),
    ('legion_segmentata_5', 'legion_segmentata_5'),
    ('legion_segmentata_6', 'legion_segmentata_6'),
    ('legion_segmentata_7', 'legion_segmentata_7'),
    ('legion_segmentata_8', 'legion_segmentata_8'),
    ('legion_segmentata_manica_1', 'legion_segmentata_manica_1'),
    ('legion_segmentata_manica_2', 'legion_segmentata_manica_2'),
    ('legion_segmentata_manica_3', 'legion_segmentata_manica_3'),
    ('legion_segmentata_manica_4', 'legion_segmentata_manica_4'),
    ('legion_segmentata_manica_5', 'legion_segmentata_manica_5'),
    ('legion_segmentata_manica_6', 'legion_segmentata_manica_6'),
    ('legion_segmentata_manica_7', 'legion_segmentata_manica_7'),
    ('legion_segmentata_manica_8', 'legion_segmentata_manica_8'),
    ('legion_segmentata_cape_1', 'legion_segmentata_cape_1'),
    ('legion_segmentata_cape_2', 'legion_segmentata_cape_2'),
    ('legion_segmentata_cape_3', 'legion_segmentata_cape_3'),
    ('legion_segmentata_cape_4', 'legion_segmentata_cape_4'),
    ('legion_segmentata_cape_5', 'legion_segmentata_cape_5'),
    ('legion_segmentata_cape_6', 'legion_segmentata_cape_6'),
    ('auxilia_cavalry_squamata_1', 'auxilia_cavalry_squamata_1'),
    ('auxilia_cavalry_squamata_2', 'auxilia_cavalry_squamata_2'),
    ('legion_squamata_1', 'legion_squamata_1'),
    ('legion_squamata_2', 'legion_squamata_2'),
    ('legion_squamata_3', 'legion_squamata_3'),
    ('legion_squamata_4', 'legion_squamata_4'),
    ('legion_squamata_5', 'legion_squamata_5'),
    ('legion_squamata_6', 'legion_squamata_6'),
    ('legion_squamata_7', 'legion_squamata_7'),
    ('legion_squamata_8', 'legion_squamata_8'),
    ('legion_squamata_9', 'legion_squamata_9'),
    ('auxilia_squamata_east_1', 'auxilia_squamata_east_1'),
    ('auxilia_squamata_east_2', 'auxilia_squamata_east_2'),
    ('auxilia_squamata_east_3', 'auxilia_squamata_east_3'),
    ('auxilia_squamata_east_4', 'auxilia_squamata_east_4'),
    ('auxilia_squamata_east_5', 'auxilia_squamata_east_5'),
    ('auxilia_squamata_east_6', 'auxilia_squamata_east_6'),
    ('oriental_squamata_1', 'oriental_squamata_1'),
    ('oriental_squamata_2', 'oriental_squamata_2'),
    ('oriental_squamata_3', 'oriental_squamata_3'),
    ('oriental_squamata_4', 'oriental_squamata_4'),
    ('legion_squamata_10', 'legion_squamata_10'),
    ('legion_squamata_11', 'legion_squamata_11'),
    ('legion_squamata_12', 'legion_squamata_12'),
    ('legion_squamata_13', 'legion_squamata_13'),
    ('legion_squamata_14', 'legion_squamata_14'),
    ('legion_squamata_cape_1', 'legion_squamata_cape_1'),
    ('legion_squamata_cape_2', 'legion_squamata_cape_2'),
    ('legion_squamata_cape_3', 'legion_squamata_cape_3'),
    ('legion_squamata_cape_4', 'legion_squamata_cape_4'),
    ('legion_squamata_cape_5', 'legion_squamata_cape_5'),
    ('musculata_1', 'musculata_1'),
    ('musculata_2', 'musculata_2'),
    ('musculata_3', 'musculata_3'),
    ('musculata_legatus_1', 'musculata_legatus_1'),
    ('musculata_legatus_2', 'musculata_legatus_2'),
    ('musculata_legatus_3', 'musculata_legatus_3'),
    ('musculata_legatus_4', 'musculata_legatus_4'),
    ('musculata_legatus_5', 'musculata_legatus_5'),
    ('musculata_legatus_6', 'musculata_legatus_6'),
    ('musculata_legatus_7', 'musculata_legatus_7'),
    ('musculata_legatus_8', 'musculata_legatus_8'),
    ('musculata_legatus_9', 'musculata_legatus_9'),
    ('musculata_legatus_10', 'musculata_legatus_10'),
    ('signifer_auxilia_hamata_1', 'signifer_auxilia_hamata_1'),
    ('signifer_legion_squamata', 'signifer_legion_squamata'),
    ('signifer_legion_hamata', 'signifer_legion_hamata'),
    ('vexilarius_legion_hamata_1', 'vexilarius_legion_hamata_1'),
    ('vexilarius_praetorian_squamata_1', 'vexilarius_praetorian_squamata_1'),
    ('praetorian_segmentata_1', 'praetorian_segmentata_1'),
    ('praetorian_segmentata_2', 'praetorian_segmentata_2'),
    ('praetorian_segmentata_3', 'praetorian_segmentata_3'),
    ('subarmalis_1', 'subarmalis_1'),
    ('subarmalis_2', 'subarmalis_2'),
    ('subarmalis_3', 'subarmalis_3'),
    ('military_tunic_1', 'military_tunic_1'),
    ('military_tunic_2', 'military_tunic_2'),
    ('military_tunic_3', 'military_tunic_3'),
    ('military_tunic_4', 'military_tunic_4'),
    ('aux_slinger', 'slinger_south'),
    ('aux_slinger_2', 'slinger_south_2'),
    ('aux_slinger_3', 'slinger_south_3'),
    ('legion_squamata_cape_pants_long_1', 'legion_squamata_cape_pants_long_1'),
    ('legion_squamata_cape_pants_long_2', 'legion_squamata_cape_pants_long_2'),
    ('legion_squamata_pants_long_1', 'legion_squamata_pants_long_1'),
    ('legion_squamata_pants_long_2', 'legion_squamata_pants_long_2'),
    ('legion_squamata_syria_1', 'legion_squamata_syria_1'),
    ('legion_squamata_syria_2', 'legion_squamata_syria_2'),
    ('legion_hamata_cape_pants_long_1', 'legion_hamata_cape_pants_long_1'),
    ('legion_hamata_cape_pants_long_2', 'legion_hamata_cape_pants_long_2'),
    ('legion_hamata_pants_long_1', 'legion_hamata_pants_long_1'),
    ('legion_hamata_pants_long_2', 'legion_hamata_pants_long_2'),
    ('garmantian_armor_1', 'garmantian_armor_1'),
    ('garmantian_armor_2', 'garmantian_armor_2'),
    ('garmantian_armor_3', 'garmantian_armor_3'),
    ('garmantian_armor_4', 'garmantian_armor_4'),
    ('garmantian_armor_5', 'garmantian_armor_5'),
    ('numidian_armor_1', 'berber_tunic_1'),
    ('numidian_armor_2', 'berber_tunic_2'),
    ('numidian_armor_3', 'berber_tunic_3'),
    ('numidian_armor_4', 'berber_tunic_4'),
    ('numidian_armor_5', 'berber_tunic_5'),
    ('nubian_tunic', 'nubian_tunic'),
    ('nubian_kilt', 'nubian_kilt'),
    ('nubian_kilt_2', 'nubian_kilt_2'),
    ('nubian_kilt_3', 'nubian_kilt_3'),
    ('nubian_kilt_4', 'nubian_kilt_4'),
    ('kilt_a', 'kilt_a'),
    ('kilt_b', 'kilt_b'),
    ('kilt_c', 'kilt_c'),
    ('kilt_d', 'kilt_d'),
    ('numidian_armor_mail_1', 'nubian_armor'),
    ('numidian_armor_mail_2', 'nubian_armor_2'),
    ('numidian_armor_mail_3', 'nubian_armor_3'),
    ('numidian_armor_mail_4', 'nubian_armor_4'),
    ('nubian_padded_armour_1', 'nubian_padded_armour_1'),
    ('nubian_padded_armour_2', 'nubian_padded_armour_2'),
    ('indian_pants', 'indian_tunic'),
    ('indian_pants_1', 'indian_tunic_blue'),
    ('indian_pants_2', 'indian_tunic_red'),
    ('celtic_naked1', 'ad_caped_trousers_celtic_01'),
    ('celtic_naked2', 'ad_caped_trousers_celtic_02'),
    ('celtic_naked3', 'ad_caped_trousers_celtic_03'),
    ('celtic_naked4', 'ad_trousers_celtic_01'),
    ('celtic_naked5', 'ad_trousers_celtic_02'),
    ('celtic_naked6', 'ad_trousers_celtic_03'),
    ('celtic_naked7', 'ad_trousers_celtic_04'),
    ('celtic_naked8', 'ad_trousers_celtic_05'),
    ('celtic_naked9', 'ad_trousers_celtic_06'),
    ('celtic_naked10', 'celtscape1'),
    ('celtic_naked11', 'celtscape2'),
    ('celtic_naked12', 'celtscape3'),
    ('celtic_naked13', 'celtsl1'),
    ('celtic_naked14', 'celtsl2'),
    ('celtic_light1', 'ad_longsleeveshirt_celtic_01'),
    ('celtic_light2', 'ad_longsleeveshirt_celtic_02'),
    ('celtic_light3', 'ad_longsleeveshirt_celtic_03'),
    ('celtic_light4', 'ad_longsleeveshirt_celtic_04'),
    ('celtic_light5', 'ad_longsleeveshirt_celtic_05'),
    ('celtic_light6', 'ad_longsleeveshirt_celtic_06'),
    ('celtic_light7', 'ad_longsleeveshirt_celtic_07'),
    ('celtic_light8', 'ad_longsleeveshirt_celtic_08'),
    ('celtic_light9', 'ad_longsleeveshirt_celtic_09'),
    ('celtic_light10', 'ad_longsleeveshirt_celtic_10'),
    ('celtic_light11', 'ad_longsleeveshirt_celtic_11'),
    ('celtic_light12', 'ad_longsleeveshirt_celtic_12'),
    ('celtic_light_noble_1', 'ad_longsleeveshirt_celtic_11'),
    ('celtic_light_noble_2', 'ad_longsleeveshirt_celtic_09'),
    ('celtic_light_noble_3', 'ad_longsleeveshirt_celtic_08'),
    ('celtic_light_noble_4', 'ad_longsleeveshirt_celtic_12'),
    ('celtic_heavy1', 'celtic_mail_ws_01'),
    ('celtic_heavy2', 'celtic_mail_ws_02'),
    ('celtic_heavy3', 'celtic_mail_ws_03'),
    ('celtic_heavy4', 'celtic_mail_ws_04'),
    ('celtic_noble_1', 'celtic_noble_mail_1'),
    ('celtic_noble_2', 'celtic_noble_mail_2'),
    ('celtic_noble_3', 'celtic_noble_mail_3'),
    ('celtic_noble_4', 'celtic_noble_mail_4'),
    ('dacian_naked1', 'ad_trousers_dacian_01'),
    ('dacian_naked2', 'ad_trousers_dacian_02'),
    ('dacian_naked3', 'ad_trousers_dacian_03'),
    ('dacian_naked4', 'dacishirtless1'),
    ('dacian_naked5', 'dacishirtless2'),
    ('dacian_naked6', 'dacishirtless3'),
    ('dacian_naked7', 'dacishirtless4'),
    ('dacian_naked8', 'dacishirtless5'),
    ('dacian_light1', 'dccloth1'),
    ('dacian_light2', 'dccloth2'),
    ('dacian_light3', 'dccloth3'),
    ('dacian_light4', 'dccloth4'),
    ('dacian_light5', 'dccloth5'),
    ('dacian_light6', 'dccloth6'),
    ('dacian_light7', 'dac_tunic'),
    ('dacian_light8', 'dac_tunic1'),
    ('dacian_light9', 'dac_tunic2'),
    ('dacian_light10', 'dac_tunic3'),
    ('dacian_light11', 'dac_tunic4'),
    ('dacian_light12', 'dac_tunic5'),
    ('dacian_noble1', 'bastarn_noble_tunic7'),
    ('dacian_noble2', 'bastarn_noble_tunic8'),
    ('dacian_noble3', 'bastarn_noble_tunic9'),
    ('dacian_noble4', 'bastarn_noble_tunic7'),
    ('dacian_noble5', 'bastarn_noble_tunic8'),
    ('dacian_noble6', 'bastarn_noble_tunic9'),
    ('dacian_medium1', 'dcstudded1'),
    ('dacian_medium2', 'dcstudded2'),
    ('dacian_medium3', 'dcstudded3'),
    ('dacian_medium4', 'dcstudded4'),
    ('dacian_medium5', 'dcstudded5'),
    ('dacian_medium6', 'dcstudded6'),
    ('dacian_heavy1', 'dcchain1'),
    ('dacian_heavy2', 'dcchain2'),
    ('dacian_heavy3', 'dcchain3'),
    ('dacian_heavy4', 'dcchain4'),
    ('dacian_heavy5', 'dcchain5'),
    ('dacian_heavy6', 'dcchain6'),
    ('germanic_completenaked1', 'germloincloth1'),
    ('germanic_completenaked2', 'germloincloth2'),
    ('germanic_completenaked3', 'germloincloth3'),
    ('germanic_completenaked4', 'germloincloth4'),
    ('germanic_completenaked5', 'germloincloth5'),
    ('germanic_completenaked6', 'germloincloth6'),
    ('germanic_naked1', 'ad_caped_trousers_germanic_01'),
    ('germanic_naked2', 'ad_caped_trousers_germanic_02'),
    ('germanic_naked4', 'gmcshirtls1'),
    ('germanic_naked5', 'gmcshirtls2'),
    ('germanic_naked6', 'gmcshirtls3'),
    ('germanic_naked7', 'gmcshirtls4'),
    ('german_body_paint_1_black', 'german_body_paint_1_black'),
    ('german_body_paint_2_black', 'german_body_paint_2_black'),
    ('german_body_paint_3_black', 'german_body_paint_3_black'),
    ('german_body_paint_4_black', 'german_body_paint_4_black'),
    ('german_body_paint_5_black', 'german_body_paint_5_black'),
    ('germanic_noble_tunic_1', 'germanic_noble_tunic_1'),
    ('germanic_noble_tunic_2', 'germanic_noble_tunic_2'),
    ('germanic_noble_tunic_3', 'germanic_noble_tunic_3'),
    ('germanic_noble_tunic_4', 'germanic_noble_tunic_4'),
    ('germanic_light1', 'ad_longsleeveshirt_germanic_01'),
    ('germanic_light2', 'ad_longsleeveshirt_germanic_02'),
    ('germanic_light4', 'ad_longsleeveshirt_germanic_04'),
    ('germanic_light5', 'germanshirt1'),
    ('germanic_light6', 'germanshirt2'),
    ('germanic_light7', 'germanshirt3'),
    ('germanic_light8', 'germanshirt4'),
    ('germanic_light9', 'germanshirt5'),
    ('germanic_light10', 'germanshirt6'),
    ('germanic_light11', 'germanshirt7'),
    ('germanic_medium1', 'grsmalshirt7'),
    ('germanic_medium2', 'grsmalshirt8'),
    ('germanic_medium3', 'grsmalshirt1'),
    ('germanic_medium4', 'grsmalshirt2'),
    ('germanic_medium5', 'grsmalshirt3'),
    ('germanic_medium6', 'grsmalshirt4'),
    ('germanic_heavy1', 'grsmalshirt5'),
    ('germanic_heavy2', 'grsmalshirt6'),
    ('germanic_noble_1', 'BL_VikingByrnie01'),
    ('germanic_noble_2', 'BL_VikingByrnie03'),
    ('germanic_noble_3', 'BL_VikingByrnie05'),
    ('germanic_noble_4', 'BL_VikingByrnie06'),
    ('germanic_noble_6', 'berserker_noble'),
    ('germanic_noble_7', 'berserker_noble_2'),
    ('germanic_noble_8', 'berserker_noble_3'),
    ('germanic_noble_9', 'berserker_noble_4'),
    ('alan_light_1', 'alan_vest_a'),
    ('alan_light_2', 'alan_vest_b'),
    ('alan_medium_1', 'alan_lamellar_vest_1'),
    ('alan_medium_2', 'alan_lamellar_vest_2'),
    ('alan_medium_3', 'alan_lamellar_vest_3'),
    ('alan_heavy_1', 'alan_lamellar_armour_full'),
    ('alan_heavy_2', 'alan_lamellar_armour_full_2'),
    ('kaftan_1', 'alan_kaftan_1'),
    ('kaftan_2', 'alan_kaftan_2'),
    ('kaftan_3', 'alan_kaftan_3'),
    ('sarmatian_light1', 'ad_light_sarmatian_01'),
    ('sarmatian_light2', 'ad_light_sarmatian_02'),
    ('sarmatian_light3', 'ad_padded_sarmatian_01'),
    ('sarmatian_light4', 'ad_padded_sarmatian_02'),
    ('sarmatian_light5', 'ad_light_sarmatian_03'),
    ('sarmatian_light6', 'ad_light_sarmatian_04'),
    ('sarmatian_light7', 'ad_light_sarmatian_05'),
    ('sarmatian_mail_1', 'sarmatian_mail_1'),
    ('sarmatian_mail_2', 'sarmatian_mail_2'),
    ('sarmatian_mail_3', 'sarmatian_mail_3'),
    ('sarmatian_mail_4', 'sarmatian_mail_4'),
    ('sarmatian_scale_1', 'sarmatian_mail_and_scale_1'),
    ('sarmatian_scale_2', 'sarmatian_mail_and_scale_2'),
    ('sarmatian_scale_3', 'sarmatian_mail_and_scale_3'),
    ('sarmatian_scale_4', 'sarmatian_mail_and_scale_4'),
    ('sarmatian_scale_9', 'sarmatian_mail_and_scale_5'),
    ('sarmatian_scale_10', 'sarmatian_mail_and_scale_6'),
    ('sarmatian_scale_5', 'sarmatian_scale_1'),
    ('sarmatian_scale_6', 'sarmatian_scale_2'),
    ('sarmatian_scale_7', 'sarmatian_scale_3'),
    ('sarmatian_scale_8', 'sarmatian_scale_4'),
    ('saka_armour_1', 'saka_armour_1'),
    ('saka_armour_2', 'saka_armour_2'),
    ('saka_armour_3', 'saka_armour_3'),
    ('saka_armour_4', 'saka_armour_4'),
    ('scythian_light1', 'ad_scythian_01'),
    ('scythian_light2', 'ad_scythian_02'),
    ('scythian_light3', 'ad_scythian_03'),
    ('scythian_light4', 'ad_scythian_04'),
    ('scythian_light5', 'ad_scythian_05'),
    ('scythian_heavy1', 'ad_linothorax_heavy_scythian_04'),
    ('scythian_heavy2', 'ad_linothorax_heavy_scythian_05'),
    ('bosporan_light1', 'bosphoran_tunic_1'),
    ('bosporan_light2', 'bosphoran_tunic_2'),
    ('bosporan_light3', 'bosphoran_tunic_3'),
    ('bosporan_light4', 'bosphoran_tunic_4'),
    ('bosphoran_scale_1', 'bosphoran_mail_and_scale_1'),
    ('bosphoran_scale_2', 'bosphoran_mail_and_scale_2'),
    ('bosphoran_scale_3', 'bosphoran_scale_1'),
    ('bosphoran_scale_4', 'bosphoran_scale_2'),
    ('bosporan_mail_1', 'bosphoran_mail_1'),
    ('bosporan_mail_2', 'bosphoran_mail_2'),
    ('bosporan_mail_3', 'bosphoran_mail_3'),
    ('caucasian_scale_heavy_1', 'caucasian_scale_heavy_1'),
    ('caucasian_scale_heavy_2', 'caucasian_scale_heavy_2'),
    ('caucasian_scale_1', 'caucasian_scale_1'),
    ('caucasian_scale_2', 'caucasian_scale_2'),
    ('armenian_tunic_1', 'armenian_tunic_1'),
    ('armenian_tunic_2', 'armenian_tunic_2'),
    ('armenian_tunic_3', 'armenian_tunic_3'),
    ('armenian_tunic_4', 'armenian_tunic_4'),
    ('armenian_mail_1', 'armenian_lamellar_1'),
    ('armenian_mail_2', 'armenian_lamellar_2'),
    ('armenian_scale_1', 'armenian_scale_1'),
    ('armenian_scale_2', 'armenian_scale_2'),
    ('persian_sheepskin_1', 'persian_sheepskin_1'),
    ('persian_sheepskin_2', 'persian_sheepskin_2'),
    ('persian_sheepskin_3', 'persian_sheepskin_3'),
    ('persian_sheepskin_4', 'persian_sheepskin_4'),
    ('persian_tunic_1', 'persian_tunic_1'),
    ('persian_tunic_2', 'persian_tunic_2'),
    ('persian_tunic_3', 'persian_tunic_3'),
    ('persian_tunic_4', 'persian_tunic_4'),
    ('parthian_tunic_1', 'parthian_tunic_1'),
    ('parthian_tunic_2', 'parthian_tunic_2'),
    ('parthian_tunic_3', 'parthian_tunic_3'),
    ('parthian_tunic_4', 'parthian_tunic_4'),
    ('parthian_mail_1', 'parthian_lamellar_1'),
    ('parthian_mail_2', 'parthian_lamellar_2'),
    ('parthian_scale_1', 'parthian_scale_1'),
    ('parthian_scale_2', 'parthian_scale_2'),
    ('parthian_scale_heavy_1', 'parthian_heavy_scale_1'),
    ('parthian_scale_heavy_2', 'parthian_heavy_scale_2'),
    ('illyrian_medium1', 'ad_celto_illyrian_armours_01'),
    ('illyrian_medium2', 'ad_celto_illyrian_armours_02'),
    ('illyrian_medium3', 'ad_celto_illyrian_armours_03'),
    ('illyrian_medium4', 'ad_illyrian_tunic_round_pectoral_01'),
    ('illyrian_medium5', 'ad_illyrian_tunic_round_pectoral_02'),
    ('illyrian_light1', 'ad_illyrian_tunic_armours_01'),
    ('illyrian_light2', 'ad_illyrian_tunic_armours_02'),
    ('iberian_light6', 'ad_iberian_tunic_01'),
    ('iberian_light5', 'ad_iberian_tunic_02'),
    ('iberian_light3', 'ad_iberian_tunic_03'),
    ('iberian_light4', 'ad_iberian_tunic_04'),
    ('iberian_heavy1', 'ad_iberian_scale_vest_01'),
    ('iberian_heavy2', 'ad_iberian_scale_vest_02'),
    ('iberian_medium1', 'ad_iberian_tunic_round_pectoral_01'),
    ('iberian_medium2', 'ad_iberian_tunic_round_pectoral_02'),
    ('iberian_medium3', 'ad_iberian_tunic_round_pectoral_03'),
    ('arabian_tunic_1', 'arabian_cloth_1'),
    ('arabian_tunic_2', 'arabian_cloth_2'),
    ('arabian_tunic_3', 'arabian_cloth_3'),
    ('arab_noble_tunic_1', 'arabian_noble_cloth_1'),
    ('arab_noble_tunic_2', 'arabian_noble_cloth_2'),
    ('arabian_armor_b', 'arabian_armor_b'),
    ('sarranid_mail_shirt', 'sarranian_mail_shirt'),
    ('syrian_scale_1', 'syrian_scale_1'),
    ('syrian_scale_2', 'syrian_scale_2'),
    ('syrian_scale_3', 'syrian_scale_3'),
    ('heavy_syrian_scale_1', 'syrian_scale_4'),
    ('heavy_syrian_scale_2', 'syrian_scale_5'),
    ('heavy_syrian_scale_3', 'syrian_scale_6'),
    ('palmyran_lamellar_armor', 'palmyran_lamellar_armor'),
    ('palmyran_lamellar_armor_2', 'palmyran_lamellar_armor_2'),
    ('palmyran_lamellar_armor_3', 'palmyran_lamellar_armor_3'),
    ('palmyran_lamellar_armor_heavy_1', 'palmyran_lamellar_armor_heavy'),
    ('palmyran_lamellar_armor_heavy_2', 'palmyran_lamellar_armor_heavy_2'),
    ('palmyran_lamellar_armor_heavy_3', 'palmyran_lamellar_armor_heavy_3'),
    ('judean_tunic_1', 'judean_tunic_1'),
    ('judean_tunic_2', 'judean_tunic_2'),
    ('judean_tunic_3', 'judean_tunic_3'),
    ('judean_tunic_4', 'judean_tunic_4'),
    ('judean_tunic_5', 'judean_tunic_5'),
    ('judean_tunic_6', 'judean_tunic_6'),
    ('judean_mail_1', 'judean_mail_1'),
    ('judean_mail_2', 'judean_mail_2'),
    ('judean_mail_3', 'judean_mail_3'),
    ('judean_mail_4', 'judean_mail_4'),
    ('judean_mail_5', 'judean_mail_5'),
    ('judean_mail_6', 'judean_mail_6'),
    ('judean_scale_1', 'judean_scale_1'),
    ('judean_scale_2', 'judean_scale_2'),
    ('linen_tunic', 'shirt_a'),
    ('robe', 'robe'),
    ('generic_poor1', 'poor_cloth_1'),
    ('generic_poor2', 'poor_cloth_2'),
    ('roman_tunic_1', 'roman_tunic_new_1'),
    ('roman_tunic_2', 'roman_tunic_new_2'),
    ('roman_tunic_3', 'roman_tunic_new_3'),
    ('roman_poor1', 'ad_roman_tunic_01'),
    ('roman_poor4', 'new_tunic_1'),
    ('roman_poor5', 'new_tunic_2'),
    ('roman_poor6', 'new_tunic_a_1'),
    ('roman_poor7', 'new_tunic_a_2'),
    ('roman_poor2', 'ad_roman_tunic_02'),
    ('roman_poor3', 'toga_2'),
    ('roman_toga', 'cavalry_toga'),
    ('roman_toga_2', 'cavalry_toga_2'),
    ('roman_toga_3', 'cavalry_toga_3'),
    ('roman_rich1', 'aristocrats_cloth_01'),
    ('roman_rich2', 'aristocrats_cloth_02'),
    ('roman_rich3', 'aristocrats_cloth_03'),
    ('roman_noble_dress_1', 'roman_noble_dress_pink'),
    ('roman_noble_dress_2', 'roman_noble_dress_blue'),
    ('roman_noble_dress_3', 'roman_noble_dress_yellow'),
    ('roman_noble_dress_4', 'roman_noble_dress_green'),
    ('roman_noble_dress_5', 'roman_noble_dress_red'),
    ('roman_noble_dress_6', 'roman_noble_dress_blue2'),
    ('roman_noble_dress_7', 'roman_noble_dress_pink2'),
    ('roman_femal_rich1_new', 'new_dress_noble_1'),
    ('roman_femal_rich2_new', 'new_dress_noble_2'),
    ('roman_femal_rich3_new', 'new_dress_noble_3'),
    ('new_dress_1', 'new_dress'),
    ('new_dress_2', 'new_dress_2'),
    ('new_dress_3', 'new_dress_3'),
    ('new_dress_4', 'new_dress_4'),
    ('egyptian_noble_dress_1', 'egyptian_noble_dress_1'),
    ('egyptian_noble_dress_2', 'egyptian_noble_dress_2'),
    ('egyptian_noble_dress_3', 'egyptian_noble_dress_3'),
    ('egyptian_noble_dress_4', 'egyptian_noble_dress_4'),
    ('nubian_noble_dress_1', 'nubian_noble_dress_1'),
    ('nubian_noble_dress_2', 'nubian_noble_dress_2'),
    ('nubian_noble_dress_3', 'nubian_noble_dress_3'),
    ('nubian_noble_dress_4', 'nubian_noble_dress_4'),
    ('nubian_peasant_dress_4', 'nubian_peasant_dress_4'),
    ('nubian_peasant_dress_3', 'nubian_peasant_dress_3'),
    ('nubian_peasant_dress_2', 'nubian_peasant_dress_2'),
    ('nubian_peasant_dress_1', 'nubian_peasant_dress_1'),
    ('german_femal_rich_1', 'germanic_dress_red'),
    ('german_femal_rich_2', 'germanic_dress_brown'),
    ('german_femal_rich_3', 'germanic_dress_green'),
    ('german_femal_rich_4', 'germanic_dress_yellow'),
    ('barb_femal_rich1', 'womans_noble_chiton2'),
    ('barb_femal_rich2', 'womans_noble_chiton3'),
    ('barb_femal_rich3', 'womans_noble_chiton4'),
    ('barb_femal_rich5', 'womans_noble_chiton6'),
    ('roman_lupa_dress', 'commoner_dress'),
    ('roman_lupa_dress_2', 'commoner_dress_2'),
    ('roman_lupa_dress_3', 'commoner_dress_3'),
    ('roman_lupa_dress_4', 'commoner_dress_4'),
    ('female_1', 'womans_chiton'),
    ('female_2', 'womans_chiton1'),
    ('female_3', 'womans_chiton2'),
    ('female_1_celt', 'pictishdress2'),
    ('female_2_celt', 'pictishdress3'),
    ('female_3_celt', 'pictishdress1'),
    ('female_4_celt', 'pictishdressverde'),
    ('peasant_dress', 'peasant_dress_b_new'),
    ('female_1_barb', 'briton_dress_b'),
    ('female_2_barb', 'briton_dress_c'),
    ('female_3_barb', 'briton_dress_d'),
    ('female_4_barb', 'briton_dress_e'),
    ('green_dress', 'green_dress'),
    ('khergit_lady_dress', 'khergit_lady_dress'),
    ('khergit_lady_dress_b', 'khergit_lady_dress_b'),
    ('sarranid_lady_dress', 'sarranid_lady_dress'),
    ('sarranid_lady_dress_b', 'sarranid_lady_dress_b'),
    ('sarranid_common_dress', 'sarranid_common_dress'),
    ('sarranid_common_dress_b', 'sarranid_common_dress_b'),
    ('sarranid_cloth_robe', 'sar_robe'),
    ('sarranid_cloth_robe_b', 'sar_robe_b'),
    ('sarranid_cloth_robe_c', 'sar_robe_c'),
    ('sarranid_cloth_robe_fancy_1', 'easterncoat4'),
    ('sarranid_cloth_robe_fancy_2', 'easterncoat1'),
    ('sarranid_cloth_robe_fancy_3', 'easterncoat2'),
    ('skirmisher_armor', 'skirmisher_armor'),
    ('archers_vest', 'archers_vest'),
    ('archers_vest_2', 'arabian_robe_a'),
    ('sarranid_leather_armor', 'sarranid_leather_armor'),
    ('sarranid_cavalry_robe', 'arabian_armor_a'),
    ('linothorax_greek1', 'a_linothorax_v3'),
    ('linothorax_greek2', 'a_linothorax_v2'),
    ('linothorax_greek3', 'a_linothorax'),
    ('linothorax_greek4', 'a_parmenion'),
    ('rawhide_coat', 'coat_of_plates_b'),
    ('pelt_coat', 'thick_coat_a'),
    ('mail_shirt', 'mail_shirt_a'),
    ('mail_hauberk', 'hauberk_a_new'),
    ('haubergeon', 'haubergeon_c'),
    ('lamellar_armor', 'lamellar_armor_b'),
    ('khergit_elite_armor', 'lamellar_armor_d'),
    ('scale_armor', 'lamellar_armor_e'),
    ('banded_armor', 'banded_armor_a'),
    ('banded_armor_2', 'banded_armor_b'),
    ('banded_armor_3', 'banded_armor_c'),
    ('bride_dress', 'bride_dress'),
    ('minotaur_armor', 'fur_cape_4'),
    ('linothorax_alexander', 'a_alexander'),
    ('armor_of_african_gods', 'coat_of_the_gods'),
    ('augustus_armor', 'armor_augustus'),
    ('hannibals_armor', 'ass_hannibal_armour'),
    ('ancient_plate_armor', 'corselet1'),
    ('ancient_plate_armor2', 'corselet2'),
    ('ancient_leather_armor', 'lcuirass1'),
    ('roman_noble_dress_7_fat', 'roman_noble_dress_pink2_fat'),
    ('female_slave1', 'slave_roba'),
    ('female_slave2', 'slave_roba1'),
    ('female_slave3', 'slave_roba2'),
    ('female_slave4', 'slave_roba3'),
    ('roman_female_augusta', 'new_dress_augusta'),
    ('roman_female_augusta_2', 'new_dress_augusta_3'),
    ('saka_dress', 'saka_dress'),
    ('seiden_dress', 'new_dress_augusta_2'),
    ('roman_rich_emperor', 'aristocrats_cloth_pruple'),
    ('roman_rich_emperor_2', 'aristocrats_cloth_pruple_2'),
    ('chinese_light_1', 'chinese_light_1'),
    ('chinese_light_2', 'chinese_light_2'),
    ('chinese_heavy_1', 'chinese_heavy_1'),
]

# base_mesh -> (script_name, skin_tone, [source_meshes_in_roman_script_brf])
BODY_ARMOR_LIMBS = {
    'BL_VikingByrnie01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'BL_VikingByrnie03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'BL_VikingByrnie05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'BL_VikingByrnie06': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'a_alexander': ('script_init_eastern_troop_2', 'default', ['boots_bar']),
    'a_linothorax': ('script_init_roman_slinger', 'default', ['body']),
    'a_linothorax_v2': ('script_init_roman_slinger', 'default', ['body']),
    'a_linothorax_v3': ('script_init_roman_slinger', 'default', ['body']),
    'a_parmenion': ('script_init_roman_slinger', 'default', ['body']),
    'ad_caped_trousers_celtic_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_caped_trousers_celtic_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_caped_trousers_celtic_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_caped_trousers_germanic_01': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'ad_caped_trousers_germanic_02': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'ad_celto_illyrian_armours_01': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'ad_celto_illyrian_armours_02': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'ad_celto_illyrian_armours_03': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'ad_iberian_scale_vest_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_scale_vest_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_03': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_04': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_round_pectoral_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_round_pectoral_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_iberian_tunic_round_pectoral_03': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_illyrian_tunic_armours_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_illyrian_tunic_armours_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_illyrian_tunic_round_pectoral_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_illyrian_tunic_round_pectoral_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_light_sarmatian_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_light_sarmatian_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_light_sarmatian_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_light_sarmatian_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_light_sarmatian_05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_linothorax_heavy_scythian_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_linothorax_heavy_scythian_05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_06': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_07': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_08': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_09': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_10': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_11': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_celtic_12': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_germanic_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_germanic_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_longsleeveshirt_germanic_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_padded_sarmatian_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_padded_sarmatian_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_roman_tunic_01': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_roman_tunic_02': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'ad_scythian_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_scythian_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_scythian_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_scythian_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_scythian_05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_05': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_celtic_06': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_dacian_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_dacian_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'ad_trousers_dacian_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_kaftan_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_kaftan_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_kaftan_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_lamellar_armour_full': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_lamellar_armour_full_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_lamellar_vest_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_lamellar_vest_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_lamellar_vest_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_vest_a': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'alan_vest_b': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'aquilifer_legion_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'aquilifer_legion_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'aquilifer_praetorian_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'arabian_armor_a': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'arabian_armor_b': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'arabian_cloth_1': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'arabian_cloth_2': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'arabian_cloth_3': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'arabian_noble_cloth_1': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'arabian_noble_cloth_2': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'arabian_robe_a': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'archers_vest': ('script_init_eastern_troop_2', 'default', ['boots_bar']),
    'aristocrats_cloth_01': ('script_init_roman_rich2', 'default', ['arms_bare_short', 'boots_short_bar']),
    'aristocrats_cloth_02': ('script_init_roman_rich2', 'default', ['arms_bare_short', 'boots_short_bar']),
    'aristocrats_cloth_03': ('script_init_roman_rich2', 'default', ['arms_bare_short', 'boots_short_bar']),
    'aristocrats_cloth_pruple': ('script_init_roman_rich2', 'default', ['arms_bare_short', 'boots_short_bar']),
    'aristocrats_cloth_pruple_2': ('script_init_roman_rich2', 'default', ['arms_bare_short', 'boots_short_bar']),
    'armenian_lamellar_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_lamellar_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_tunic_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_tunic_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_tunic_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armenian_tunic_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'armor_augustus': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'ass_hannibal_armour': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_cavalry_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_cavalry_hamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_cavalry_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_cavalry_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_hamata_east_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_hamata_east_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'auxilia_squamata_east_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'banded_armor_a': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'banded_armor_b': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'banded_armor_c': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'bastarn_noble_tunic7': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bastarn_noble_tunic8': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bastarn_noble_tunic9': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'berber_tunic_1': ('script_init_roman_slinger', 'black3', ['body_black3']),
    'berber_tunic_2': ('script_init_roman_slinger', 'black3', ['body_black3']),
    'berber_tunic_3': ('script_init_roman_slinger', 'black3', ['body_black3']),
    'berber_tunic_4': ('script_init_armor_merc', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'berber_tunic_5': ('script_init_armor_merc', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'berserker_noble': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'berserker_noble_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'berserker_noble_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'berserker_noble_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_mail_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_mail_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_mail_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_mail_and_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_mail_and_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_tunic_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_tunic_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_tunic_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bosphoran_tunic_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'bride_dress': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'briton_dress_b': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'briton_dress_c': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'briton_dress_d': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'briton_dress_e': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'caucasian_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'caucasian_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'caucasian_scale_heavy_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'caucasian_scale_heavy_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'cavalry_toga': ('script_init_roman_rich', 'default', ['arms_bare', 'boots_short_bar']),
    'cavalry_toga_2': ('script_init_roman_rich', 'default', ['arms_bare', 'boots_short_bar']),
    'cavalry_toga_3': ('script_init_roman_rich', 'default', ['arms_bare', 'boots_short_bar']),
    'celtic_mail_ws_01': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_mail_ws_02': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_mail_ws_03': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_mail_ws_04': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_noble_mail_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_noble_mail_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_noble_mail_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtic_noble_mail_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtscape1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtscape2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtscape3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtsl1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'celtsl2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'centurio_legion_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'centurio_legion_hamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'centurio_praetorian_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'centurio_praetorian_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_aux_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_aux_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_hamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_hamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_squamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'cenutrio_legion_squamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'chinese_heavy_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'chinese_light_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'chinese_light_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'coat_of_plates_b': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'coat_of_the_gods': ('script_init_roman_simple', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'commoner_dress': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'commoner_dress_2': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'commoner_dress_3': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'commoner_dress_4': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'corselet1': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'corselet2': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'dac_tunic': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dac_tunic1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dac_tunic2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dac_tunic3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dac_tunic4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dac_tunic5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dacishirtless1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dacishirtless2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dacishirtless3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dacishirtless4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dacishirtless5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcchain6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dccloth6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'dcstudded6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'easterncoat1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'easterncoat2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'easterncoat4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'egyptian_noble_dress_1': ('script_init_dress_arms2_long_legs', 'rugged', ['woman_dress_arms2_brown', 'female_legs_long_brown']),
    'egyptian_noble_dress_2': ('script_init_dress_arms2_long_legs', 'rugged', ['woman_dress_arms2_brown', 'female_legs_long_brown']),
    'egyptian_noble_dress_3': ('script_init_dress_arms2_long_legs', 'rugged', ['woman_dress_arms2_brown', 'female_legs_long_brown']),
    'egyptian_noble_dress_4': ('script_init_dress_arms2_long_legs', 'rugged', ['woman_dress_arms2_brown', 'female_legs_long_brown']),
    'fur_cape_4': ('ORIG_FORCE_SHOW_BODY', 'default', ['body']),
    'garmantian_armor_1': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'garmantian_armor_2': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'garmantian_armor_3': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'garmantian_armor_4': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'garmantian_armor_5': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'german_body_paint_1_black': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'german_body_paint_2_black': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'german_body_paint_3_black': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'german_body_paint_4_black': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'german_body_paint_5_black': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanic_dress_brown': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'germanic_dress_green': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'germanic_dress_red': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'germanic_dress_yellow': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'germanic_noble_tunic_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanic_noble_tunic_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanic_noble_tunic_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanic_noble_tunic_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germanshirt7': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'germloincloth1': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'germloincloth2': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'germloincloth3': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'germloincloth4': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'germloincloth5': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'germloincloth6': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'gladiator': ('ORIG_FORCE_SHOW_BODY', 'default', ['body']),
    'gladiator1': ('ORIG_FORCE_SHOW_BODY', 'default', ['body']),
    'gladiator6': ('ORIG_FORCE_SHOW_BODY', 'default', ['body']),
    'gladiator7': ('ORIG_FORCE_SHOW_BODY', 'default', ['body']),
    'gmcshirtls1': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'gmcshirtls2': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'gmcshirtls3': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'gmcshirtls4': ('script_init_pants_long_german', 'default', ['body_upper', 'boots_short_bar']),
    'green_dress': ('script_init_dress_arms_sarmatian', 'default', ['woman_dress_arms_sarmatian', 'boots_short_bar']),
    'grsmalshirt1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt7': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'grsmalshirt8': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'haubergeon_c': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'hauberk_a_new': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'indian_tunic': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'indian_tunic_blue': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'indian_tunic_red': ('script_init_pants_long', 'black3', ['body_upper_black3', 'boots_bar_black3']),
    'judean_mail_1': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_mail_2': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_mail_3': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_mail_4': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_mail_5': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_mail_6': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_scale_1': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_scale_2': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_1': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_2': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_3': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_4': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_5': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'judean_tunic_6': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'khergit_lady_dress': ('script_init_dress_arms_sarmatian', 'default', ['woman_dress_arms_sarmatian', 'boots_short_bar']),
    'khergit_lady_dress_b': ('script_init_dress_arms_sarmatian', 'default', ['woman_dress_arms_sarmatian', 'boots_short_bar']),
    'kilt_a': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'kilt_b': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'kilt_c': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'kilt_d': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'lamellar_armor_b': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'lamellar_armor_d': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'lamellar_armor_e': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'lcuirass1': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_10': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_11': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_13': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_14': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_15': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_16': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_7': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_8': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_9': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_7': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_8': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_pants_long_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_hamata_cape_pants_long_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_hamata_cape_pants_long_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_cape_pants_long_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_hamata_pants_long_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_hamata_pants_long_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_segmentata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_7': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_8': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_cape_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_1': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_2': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_3': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_4': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_5': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_6': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_7': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_segmentata_manica_8': ('script_set_roman_clothing_3', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_10': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_11': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_12': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_13': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_14': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_7': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_8': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_9': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'legion_squamata_cape_pants_long_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_squamata_cape_pants_long_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_squamata_pants_long_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_squamata_pants_long_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_squamata_syria_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'legion_squamata_syria_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'mail_shirt_a': ('script_init_armor_merc', 'default', ['arms_bare', 'boots_bar']),
    'military_tunic_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'military_tunic_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'military_tunic_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'military_tunic_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_10': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_5': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_6': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_7': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_8': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'musculata_legatus_9': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'new_dress': ('script_init_dress_new', 'default', ['female_body', 'female_body_feet']),
    'new_dress_2': ('script_init_dress_new', 'default', ['female_body', 'female_body_feet']),
    'new_dress_3': ('script_init_dress_new', 'default', ['female_body', 'female_body_feet']),
    'new_dress_4': ('script_init_dress_new', 'default', ['female_body', 'female_body_feet']),
    'new_dress_augusta': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'new_dress_augusta_2': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'new_dress_augusta_3': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'new_dress_noble_1': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'new_dress_noble_2': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'new_dress_noble_3': ('script_init_dress_arms2', 'default', ['woman_dress_arms2', 'female_body_feet']),
    'new_tunic_1': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'new_tunic_2': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'new_tunic_a_1': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'new_tunic_a_2': ('script_init_roman_poor', 'default', ['arms_bare', 'boots_bar']),
    'nubian_armor': ('script_init_roman_simple', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'nubian_armor_2': ('script_init_roman_simple', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'nubian_armor_3': ('script_init_roman_simple', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'nubian_armor_4': ('script_init_roman_simple', 'black3', ['arms_bare_black3', 'boots_bar_black3']),
    'nubian_kilt': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'nubian_kilt_2': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'nubian_kilt_3': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'nubian_kilt_4': ('script_init_pants_long', 'nubian', ['body_upper_african', 'boots_bar_african']),
    'nubian_noble_dress_1': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_noble_dress_2': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_noble_dress_3': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_noble_dress_4': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_padded_armour_1': ('script_init_roman_simple', 'nubian', ['arms_bare_african', 'boots_bar_african']),
    'nubian_padded_armour_2': ('script_init_roman_simple', 'nubian', ['arms_bare_african', 'boots_bar_african']),
    'nubian_peasant_dress_1': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_peasant_dress_2': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_peasant_dress_3': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_peasant_dress_4': ('script_init_dress_arms_nubian', 'nubian', ['female_upper_body_very_black', 'woman_dress_foot_very_black']),
    'nubian_tunic': ('script_init_roman_slinger', 'nubian', ['body_african']),
    'oriental_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'oriental_squamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'oriental_squamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'oriental_squamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'palmyran_lamellar_armor': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'palmyran_lamellar_armor_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'palmyran_lamellar_armor_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'palmyran_lamellar_armor_heavy': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'palmyran_lamellar_armor_heavy_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'palmyran_lamellar_armor_heavy_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_heavy_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_heavy_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_lamellar_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_lamellar_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_tunic_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_tunic_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_tunic_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'parthian_tunic_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'peasant_dress_b_new': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'persian_sheepskin_1': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'persian_sheepskin_2': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'persian_sheepskin_3': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'persian_sheepskin_4': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'persian_tunic_1': ('script_init_persian', 'rugged', ['persian_tunic_1_skin_rugged', 'arms_bare_short_rugged', 'boots_short_bar_rugged']),
    'persian_tunic_2': ('script_init_persian', 'rugged', ['persian_tunic_1_skin_rugged', 'arms_bare_short_rugged', 'boots_short_bar_rugged']),
    'persian_tunic_3': ('script_init_persian', 'rugged', ['persian_tunic_1_skin_rugged', 'arms_bare_short_rugged', 'boots_short_bar_rugged']),
    'persian_tunic_4': ('script_init_persian', 'rugged', ['persian_tunic_1_skin_rugged', 'arms_bare_short_rugged', 'boots_short_bar_rugged']),
    'pictishdress1': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'pictishdress2': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'pictishdress3': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'pictishdressverde': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'poor_cloth_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'poor_cloth_2': ('script_init_roman_rich', 'default', ['arms_bare', 'boots_short_bar']),
    'praetorian_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_hamata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_hamata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_hamata_4': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_segmentata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_segmentata_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'praetorian_segmentata_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'robe': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'roman_noble_dress_blue': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_blue2': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_green': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_pink': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_pink2': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_pink2_fat': ('script_init_dress_arms3_fat', 'default', ['woman_dress_arms3_fat', 'female_body_feet']),
    'roman_noble_dress_red': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_noble_dress_yellow': ('script_init_dress_arms3', 'default', ['woman_dress_arms3', 'female_body_feet']),
    'roman_tunic_new_1': ('script_init_roman_simple', 'default', ['arms_bare', 'boots_bar']),
    'roman_tunic_new_2': ('script_init_roman_simple', 'default', ['arms_bare', 'boots_bar']),
    'roman_tunic_new_3': ('script_init_roman_simple', 'default', ['arms_bare', 'boots_bar']),
    'saka_armour_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'saka_armour_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'saka_armour_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'saka_armour_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'saka_dress': ('script_init_dress_no_arms', 'default', ['boots_short_bar']),
    'sar_robe': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'sar_robe_b': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'sar_robe_c': ('script_init_eastern_troop', 'rugged', ['boots_short_bar_rugged']),
    'sarmatian_mail_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_mail_and_scale_6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_scale_1': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_scale_2': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_scale_3': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarmatian_scale_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'sarranian_mail_shirt': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'sarranid_common_dress': ('script_init_dress_no_arms', 'rugged', ['woman_dress_foot_brown']),
    'sarranid_common_dress_b': ('script_init_dress_no_arms', 'rugged', ['woman_dress_foot_brown']),
    'sarranid_lady_dress': ('script_init_dress_no_arms', 'rugged', ['woman_dress_foot_brown']),
    'sarranid_lady_dress_b': ('script_init_dress_no_arms', 'rugged', ['woman_dress_foot_brown']),
    'sarranid_leather_armor': ('script_init_eastern_troop_2', 'rugged', ['boots_bar_rugged']),
    'shirt_a': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'signifer_auxilia_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'signifer_legion_hamata': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'signifer_legion_squamata': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'skirmisher_armor': ('script_init_eastern_troop_2', 'default', ['boots_bar']),
    'slave_roba': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'slave_roba1': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'slave_roba2': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'slave_roba3': ('script_init_dress_boobs_new', 'default', ['female_body_boobs']),
    'slinger_south': ('script_init_roman_slinger', 'default', ['body']),
    'slinger_south_2': ('script_init_roman_slinger', 'default', ['body']),
    'slinger_south_3': ('script_init_roman_slinger', 'default', ['body']),
    'subarmalis_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'subarmalis_2': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'subarmalis_3': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'syrian_scale_1': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'syrian_scale_2': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'syrian_scale_3': ('script_set_roman_clothing_2', 'default', ['arms_bare', 'boots_short_bar']),
    'syrian_scale_4': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'syrian_scale_5': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'syrian_scale_6': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'thick_coat_a': ('script_init_eastern_troop', 'default', ['boots_short_bar']),
    'toga_2': ('script_init_roman_slinger', 'default', ['body']),
    'vexilarius_legion_hamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'vexilarius_praetorian_squamata_1': ('script_set_roman_clothing', 'default', ['arms_bare', 'boots_bar']),
    'womans_chiton': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_chiton1': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_chiton2': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_noble_chiton2': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_noble_chiton3': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_noble_chiton4': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
    'womans_noble_chiton6': ('script_init_dress_arms', 'default', ['woman_dress_arms', 'boots_short_bar']),
}


# ---------------------------------------------------------------------------
# Exact Binary BRF Parser & Bit-for-Bit Mesh Cloner
# ---------------------------------------------------------------------------

def pack_str(s: str) -> bytes:
    b = s.encode("latin1")
    return struct.pack("<I", len(b)) + b


def read_str(data: bytes, off: int) -> Tuple[str, int]:
    if off + 4 > len(data):
        raise ValueError(f"Unexpected EOF reading string length at {off}")
    n = struct.unpack_from("<I", data, off)[0]
    off += 4
    if n > 4096 or off + n > len(data):
        raise ValueError(f"Invalid string length {n} at {off - 4} (len={len(data)})")
    return data[off:off + n].decode("latin1"), off + n


def read_u32(data: bytes, off: int) -> Tuple[int, int]:
    if off + 4 > len(data):
        raise ValueError(f"Unexpected EOF reading u32 at {off}")
    return struct.unpack_from("<I", data, off)[0], off + 4


@dataclass
class MeshEntry:
    name: str
    flags: int
    material: str
    raw_bytes: bytes
    after_name_off: int   # offset relative to raw_bytes start
    after_mat_off: int    # offset relative to raw_bytes start
    nskin: int
    nframes: int

    def payload_fingerprint(self) -> bytes:
        return hashlib.sha256(self.raw_bytes[self.after_name_off:]).digest()


@dataclass
class BrfSection:
    kind: str
    raw_bytes: bytes                 # full section bytes including section tag + count + entries
    meshes: List[MeshEntry] = field(default_factory=list)
    materials: List[str] = field(default_factory=list)


@dataclass
class BrfFile:
    filename: str
    path: str
    version: int                     # 1 for 'rfver 1', 0 for legacy M&B 1.011
    sections: List[BrfSection]
    raw_size: int


def parse_mesh_entry(data: bytes, start: int) -> Tuple[MeshEntry, int]:
    off = start
    name, off = read_str(data, off)
    after_name = off
    flags, off = read_u32(data, off)
    material, off = read_str(data, off)
    after_mat = off

    npos, off = read_u32(data, off)
    off += npos * 12

    nskin, off = read_u32(data, off)
    for _ in range(nskin):
        off += 4  # bone_idx
        nw, off = read_u32(data, off)
        off += nw * 8

    nframes, off = read_u32(data, off)
    for _ in range(nframes):
        off += 4  # frame time
        fp, off = read_u32(data, off)
        off += fp * 12
        fn, off = read_u32(data, off)
        off += fn * 12

    nverts, off = read_u32(data, off)
    vsize = 28
    if not (flags & 0x00020000):
        vsize += 8   # second UV channel
    if flags & 0x00010000:
        vsize += 13  # tangent (3*f32) + handedness (i8)
    off += nverts * vsize

    nfaces, off = read_u32(data, off)
    off += nfaces * 12

    if off > len(data):
        raise ValueError(f"Mesh {name!r} overran EOF ({off} > {len(data)})")

    entry = MeshEntry(
        name=name,
        flags=flags,
        material=material,
        raw_bytes=data[start:off],
        after_name_off=after_name - start,
        after_mat_off=after_mat - start,
        nskin=nskin,
        nframes=nframes,
    )
    return entry, off


def _skip_body_part(data: bytes, off: int) -> int:
    ptype, off = read_str(data, off)
    if ptype == "manifold":
        nv, off = read_u32(data, off)
        off += nv * 12
        nf, off = read_u32(data, off)
        for _ in range(nf):
            off += 8  # orient + flags
            k, off = read_u32(data, off)
            off += k * 4
    elif ptype == "capsule":
        off += 32  # radius + centerA + centerB + flags
    elif ptype == "sphere":
        off += 20  # radius + center + flags
    elif ptype == "face":
        k, off = read_u32(data, off)
        off += k * 12 + 4
    else:
        raise ValueError(f"Unknown body part type: {ptype!r}")
    return off


def parse_brf(path: str) -> BrfFile:
    with open(path, "rb") as f:
        data = f.read()

    off = 0
    tag, next_off = read_str(data, off)
    if tag == "rfver ":
        version, off = read_u32(data, next_off)
    else:
        version = 0
        off = 0

    sections: List[BrfSection] = []
    saw_end = False

    while off < len(data):
        sec_start = off
        sec, off = read_str(data, off)
        if sec == "end":
            saw_end = True
            break

        cnt, off = read_u32(data, off)
        meshes: List[MeshEntry] = []
        materials: List[str] = []

        if sec == "mesh":
            for _ in range(cnt):
                entry, off = parse_mesh_entry(data, off)
                meshes.append(entry)
        elif sec == "material":
            for _ in range(cnt):
                mname, off = read_str(data, off)
                materials.append(mname)
                off += 4  # flags
                for _ in range(5 + (1 if version >= 1 else 0)):
                    _, off = read_str(data, off)
                off += 16  # r, g, b, coeff
        elif sec == "texture":
            for _ in range(cnt):
                _, off = read_str(data, off)
                off += 4  # flags
        elif sec == "shader":
            for _ in range(cnt):
                _, off = read_str(data, off)  # name
                off += 8  # flags + requires
                _, off = read_str(data, off)  # technique
                has_fb, off = read_u32(data, off)
                if has_fb:
                    _, off = read_str(data, off)
                nopt, off = read_u32(data, off)
                off += nopt * 16
        elif sec == "body":
            for _ in range(cnt):
                _, off = read_str(data, off)
                pstart = off
                sub, off = read_str(data, off)
                if sub == "composite":
                    nparts, off = read_u32(data, off)
                    for _ in range(nparts):
                        off = _skip_body_part(data, off)
                else:
                    off = _skip_body_part(data, pstart)
        elif sec == "skeleton":
            for _ in range(cnt):
                _, off = read_str(data, off)
                nb, off = read_u32(data, off)
                for _ in range(nb):
                    off += 4
                    _, off = read_str(data, off)
                    off += 52
        elif sec == "skeleton_anim":
            for _ in range(cnt):
                _, off = read_str(data, off)
                nb, off = read_u32(data, off)
                for _ in range(nb):
                    nr, off = read_u32(data, off)
                    off += nr * 20
                nt, off = read_u32(data, off)
                off += nt * 16
        else:
            raise ValueError(f"Unknown BRF section {sec!r} in {path}")

        sections.append(BrfSection(
            kind=sec,
            raw_bytes=data[sec_start:off],
            meshes=meshes,
            materials=materials,
        ))

    if not saw_end:
        raise ValueError(f"BRF {path} missing 'end' trailer")
    if off != len(data):
        raise ValueError(f"BRF {path} has {len(data) - off} trailing bytes after 'end'")

    return BrfFile(
        filename=os.path.basename(path),
        path=path,
        version=version,
        sections=sections,
        raw_size=len(data),
    )


def clone_mesh_bytes(src: MeshEntry, new_name: str, new_material: Optional[str] = None) -> bytes:
    """Bit-for-bit clone of a BRF mesh payload with a new name and optional material swap."""
    if new_material is None or new_material == src.material:
        return pack_str(new_name) + src.raw_bytes[src.after_name_off:]
    return (
        pack_str(new_name)
        + struct.pack("<I", src.flags)
        + pack_str(new_material)
        + src.raw_bytes[src.after_mat_off:]
    )


def cloned_payload_fingerprint(src: MeshEntry, new_material: Optional[str] = None) -> bytes:
    """SHA-256 of the post-name bytes that clone_mesh_bytes() will emit."""
    if new_material is None or new_material == src.material:
        post_name = src.raw_bytes[src.after_name_off:]
    else:
        post_name = (
            struct.pack("<I", src.flags)
            + pack_str(new_material)
            + src.raw_bytes[src.after_mat_off:]
        )
    return hashlib.sha256(post_name).digest()


def write_standalone_brf(out_path: str, mesh_blobs: List[bytes]) -> int:
    """Write a pure rfver 1 mesh BRF atomically."""
    chunks = [
        pack_str("rfver "),
        struct.pack("<I", 1),
        pack_str("mesh"),
        struct.pack("<I", len(mesh_blobs)),
    ]
    chunks.extend(mesh_blobs)
    chunks.append(pack_str("end"))
    payload = b"".join(chunks)
    _atomic_write(out_path, payload)
    return len(payload)


def write_brf_with_appended_meshes(brf: BrfFile, new_blobs: List[bytes]) -> int:
    """
    Append new_blobs to the BRF's mesh section while preserving header and all
    non-mesh sections (e.g. trailing 'body' in native_arabian_stuff.brf and
    mod_instruments.brf) verbatim byte-for-byte.
    """
    if brf.version != 1:
        raise ValueError(f"Refusing in-place injection into legacy ver={brf.version} BRF {brf.filename}")

    chunks: List[bytes] = [pack_str("rfver "), struct.pack("<I", 1)]
    injected = False
    for sec in brf.sections:
        if sec.kind == "mesh" and not injected:
            orig_cnt = len(sec.meshes)
            new_cnt = orig_cnt + len(new_blobs)
            chunks.append(pack_str("mesh"))
            chunks.append(struct.pack("<I", new_cnt))
            # Copy original raw mesh entries verbatim (skipping 'mesh' str + u32 count = 12 bytes)
            chunks.append(sec.raw_bytes[12:])
            chunks.extend(new_blobs)
            injected = True
        else:
            chunks.append(sec.raw_bytes)

    if not injected:
        raise ValueError(f"BRF {brf.filename} has no mesh section")

    chunks.append(pack_str("end"))
    payload = b"".join(chunks)
    _atomic_write(brf.path, payload)
    return len(payload)


def _atomic_write(path: str, data: bytes) -> None:
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".brf_tmp_", dir=d)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


# ---------------------------------------------------------------------------
# Global Mesh Index & Attachment Planner
# ---------------------------------------------------------------------------

SUBMESH_RE = re.compile(r"^(.+?)(?:\.lod(\d+))?(?:\.(\d+))?$")


@dataclass
class BaseMeshState:
    base: str
    brf_files: Set[str] = field(default_factory=set)
    max_sub_idx: int = 0
    lod_levels: Set[int] = field(default_factory=set)
    # lod_level (0..4) -> set of post-name payload fingerprints on existing submeshes
    sub_fingerprints: Dict[int, Set[bytes]] = field(default_factory=dict)
    # lod_level (0..4) -> dict[sub_idx -> fingerprint]
    sub_by_idx: Dict[int, Dict[int, bytes]] = field(default_factory=dict)


def scan_all_brfs(resource_dir: str) -> Tuple[
    Dict[str, BrfFile],
    Dict[str, List[Tuple[str, MeshEntry]]],
    Dict[str, MeshEntry],
    Set[str],
]:
    brfs: Dict[str, BrfFile] = {}
    mesh_registry: Dict[str, List[Tuple[str, MeshEntry]]] = {}
    source_meshes: Dict[str, MeshEntry] = {}
    all_materials: Set[str] = set()

    for fn in sorted(os.listdir(resource_dir)):
        if not fn.lower().endswith(".brf"):
            continue
        p = os.path.join(resource_dir, fn)
        brf = parse_brf(p)
        brfs[fn] = brf
        for sec in brf.sections:
            all_materials.update(sec.materials)
            for m in sec.meshes:
                mesh_registry.setdefault(m.name, []).append((fn, m))
                if fn in SOURCE_BRFS and m.name not in source_meshes:
                    source_meshes[m.name] = m

    return brfs, mesh_registry, source_meshes, all_materials


def collect_base_states(
    target_bases: Set[str],
    mesh_registry: Dict[str, List[Tuple[str, MeshEntry]]],
) -> Dict[str, BaseMeshState]:
    states: Dict[str, BaseMeshState] = {b: BaseMeshState(base=b) for b in target_bases}

    for mesh_name, entries in mesh_registry.items():
        # Fast candidate extraction: check exact base, stripping optional .<digits> and .lod<L>
        m = SUBMESH_RE.match(mesh_name)
        if not m:
            continue
        cand_base = m.group(1)
        lod_str = m.group(2)
        sub_str = m.group(3)

        # Also handle edge case where base itself ends with .<digits> (not present here,
        # but check exact mesh_name first)
        if mesh_name in states:
            st = states[mesh_name]
            for fn, _ in entries:
                st.brf_files.add(fn)
            continue

        if cand_base not in states:
            continue

        st = states[cand_base]
        lod = int(lod_str) if lod_str is not None else 0
        if lod > 0:
            st.lod_levels.add(lod)
        for fn, entry in entries:
            st.brf_files.add(fn)
            if sub_str is not None:
                idx = int(sub_str)
                if idx > st.max_sub_idx:
                    st.max_sub_idx = idx
                fp = entry.payload_fingerprint()
                st.sub_fingerprints.setdefault(lod, set()).add(fp)
                st.sub_by_idx.setdefault(lod, {})[idx] = fp

    return states


def resolve_source_for_lod(
    src_base: str,
    lod: int,
    source_meshes: Dict[str, MeshEntry],
) -> MeshEntry:
    if lod == 0:
        if src_base not in source_meshes:
            raise KeyError(f"Source mesh {src_base!r} not found in source BRFs")
        return source_meshes[src_base]
    if lod == 1:
        cand = f"{src_base}.lod1"
        if cand in source_meshes:
            return source_meshes[cand]
        return source_meshes[src_base]
    # lod >= 2: use .lod2 if available, else .lod1, else lod0
    for suf in (".lod2", ".lod1", ""):
        cand = src_base + suf
        if cand in source_meshes:
            return source_meshes[cand]
    raise KeyError(f"Source mesh {src_base!r} not found in source BRFs")


@dataclass
class AttachmentSpec:
    base_mesh: str
    category: str          # "male", "female", "hand", "veil", "bracelet", "cape"
    src_base: str
    mat_swap: Optional[str] = None


def build_attachment_specs(
    hand_material: str,
    include_extras: bool = True,
) -> Tuple[List[AttachmentSpec], Set[str]]:
    specs: List[AttachmentSpec] = []
    # Map base_mesh -> list of AttachmentSpec (preserving deterministic order)
    seen_pairs: Set[Tuple[str, str, Optional[str]]] = set()

    def add(base: str, cat: str, src: str, mat_swap: Optional[str] = None) -> None:
        key = (base, src, mat_swap)
        if key not in seen_pairs:
            seen_pairs.add(key)
            specs.append(AttachmentSpec(base_mesh=base, category=cat, src_base=src, mat_swap=mat_swap))

    # 1. All 555 body armors (548 unique base meshes)
    for base_mesh in sorted(BODY_ARMOR_LIMBS):
        script_name, _tone, limb_sources = BODY_ARMOR_LIMBS[base_mesh]
        is_female = "dress" in script_name
        cat = "female" if is_female else "male"
        for src in limb_sources:
            add(base_mesh, cat, src, None)

    # 2. All 14 hand armors (28 L/R base meshes)
    for _iid, left_m, right_m in HAND_ARMOR_ITEMS:
        mat_swap = None if hand_material == "skin" else hand_material
        add(left_m, "hand", "m_handL", mat_swap)
        add(right_m, "hand", "m_handR", mat_swap)

    # 3. Safe static cosmetic extras
    if include_extras:
        for _iid, veil_m in VEIL_HAIR_ITEMS:
            add(veil_m, "veil", "hair_1", None)
        for _iid, brac_m in BRACELET_ITEMS:
            add(brac_m, "bracelet", "braclets_2", None)
        for _iid, cape_base, cape_srcs in CAPE_ITEMS:
            for cs in cape_srcs:
                add(cape_base, "cape", cs, None)

    target_bases = {s.base_mesh for s in specs}
    return specs, target_bases


# ---------------------------------------------------------------------------
# Execution & Strict Validator
# ---------------------------------------------------------------------------

def plan_injections(
    specs: List[AttachmentSpec],
    states: Dict[str, BaseMeshState],
    mesh_registry: Dict[str, List[Tuple[str, MeshEntry]]],
    source_meshes: Dict[str, MeshEntry],
) -> Tuple[
    Dict[str, List[Tuple[str, str, bytes]]],  # target_brf -> [(category, new_name, blob)]
    int,                                       # skipped_already_present
]:
    # Group specs by base mesh in deterministic order
    by_base: Dict[str, List[AttachmentSpec]] = {}
    for s in specs:
        by_base.setdefault(s.base_mesh, []).append(s)

    planned_by_brf: Dict[str, List[Tuple[str, str, bytes]]] = {}
    new_names_global: Set[str] = set()
    skipped_present = 0

    for base in sorted(by_base):
        st = states[base]
        if not st.brf_files:
            raise RuntimeError(f"Base mesh {base!r} was not found in any BRF!")
        if len(st.brf_files) != 1:
            raise RuntimeError(f"Base mesh {base!r} spans multiple BRFs: {sorted(st.brf_files)}")
        target_brf = next(iter(st.brf_files))
        if target_brf not in ALLOWED_TARGET_BRFS:
            raise RuntimeError(f"Target BRF {target_brf!r} for {base!r} is outside ALLOWED_TARGET_BRFS!")

        lods = [0] + sorted(st.lod_levels)
        next_idx = st.max_sub_idx + 1

        for spec in by_base[base]:
            # Check idempotency across all required LODs
            all_present = True
            for lod in lods:
                src_entry = resolve_source_for_lod(spec.src_base, lod, source_meshes)
                fp = cloned_payload_fingerprint(src_entry, spec.mat_swap)
                if fp not in st.sub_fingerprints.get(lod, set()):
                    all_present = False
                    break

            if all_present:
                skipped_present += len(lods)
                continue

            idx = next_idx
            next_idx += 1

            for lod in lods:
                src_entry = resolve_source_for_lod(spec.src_base, lod, source_meshes)
                new_name = f"{base}.{idx}" if lod == 0 else f"{base}.lod{lod}.{idx}"
                if new_name in mesh_registry or new_name in new_names_global:
                    raise RuntimeError(f"Mesh name collision detected: {new_name!r}")
                new_names_global.add(new_name)
                blob = clone_mesh_bytes(src_entry, new_name, spec.mat_swap)
                planned_by_brf.setdefault(target_brf, []).append((spec.category, new_name, blob))

    return planned_by_brf, skipped_present


def load_ini_resources(module_ini_path: str) -> Set[str]:
    if not os.path.exists(module_ini_path):
        return set()
    with open(module_ini_path, "r", encoding="latin1") as f:
        txt = f.read()
    return {
        m.group(1).strip() + ".brf"
        for m in re.finditer(r"^\s*load_mod_resource\s*=\s*(\S+)", txt, re.M)
    }


def validate_all(
    resource_dir: str,
    module_ini_path: str,
    hand_material: str,
    include_extras: bool,
) -> bool:
    print(f"=== Validating all BRFs in {resource_dir} ===")
    brfs, mesh_registry, source_meshes, all_materials = scan_all_brfs(resource_dir)
    print(f"[OK] Parsed {len(brfs)} BRFs with 0 errors ({len(mesh_registry)} unique mesh names, {len(all_materials)} materials)")

    loaded_brfs = load_ini_resources(module_ini_path)
    loaded_materials: Set[str] = set()
    loaded_mesh_dups: Dict[str, List[str]] = {}
    all_dups: Dict[str, List[str]] = {}

    for fn, brf in brfs.items():
        if fn in loaded_brfs:
            for sec in brf.sections:
                loaded_materials.update(sec.materials)

    for mname, entries in mesh_registry.items():
        if len(entries) > 1:
            all_dups[mname] = [fn for fn, _ in entries]
            loaded_hits = [fn for fn, _ in entries if fn in loaded_brfs]
            if len(loaded_hits) > 1:
                loaded_mesh_dups[mname] = loaded_hits

    if loaded_mesh_dups:
        print(f"[FAIL] Duplicate mesh names in loaded BRFs: {loaded_mesh_dups}")
        return False
    print(f"[OK] 0 duplicate mesh names across all {len(loaded_brfs)} loaded BRFs "
          f"(unloaded BRF pre-existing duplicates: {len(all_dups)}: {list(all_dups.keys())})")

    specs, target_bases = build_attachment_specs(hand_material=hand_material, include_extras=include_extras)
    states = collect_base_states(target_bases, mesh_registry)

    by_base: Dict[str, List[AttachmentSpec]] = {}
    for s in specs:
        by_base.setdefault(s.base_mesh, []).append(s)

    missing_items: List[str] = []
    bad_materials: Set[str] = set()
    checked_submeshes = 0
    lod_counts = {0: 0, 1: 0, 2: 0, 3: 0, 4: 0}

    for base, blist in sorted(by_base.items()):
        st = states[base]
        lods = [0] + sorted(st.lod_levels)
        for spec in blist:
            # Verify LOD0 and EVERY existing LOD L have the exact attachment at matching .N index
            lod0_src = resolve_source_for_lod(spec.src_base, 0, source_meshes)
            lod0_fp = cloned_payload_fingerprint(lod0_src, spec.mat_swap)
            mat_name = spec.mat_swap if spec.mat_swap is not None else lod0_src.material
            if mat_name not in loaded_materials:
                bad_materials.add(mat_name)

            matching_indices = [
                idx for idx, fp in st.sub_by_idx.get(0, {}).items() if fp == lod0_fp
            ]
            if not matching_indices:
                missing_items.append(f"{base} missing LOD0 {spec.src_base}")
                continue

            # Verify at least one matching .N index exists consistently across ALL LODs
            consistent = False
            for idx in matching_indices:
                ok_all = True
                for lod in lods:
                    src_l = resolve_source_for_lod(spec.src_base, lod, source_meshes)
                    fp_l = cloned_payload_fingerprint(src_l, spec.mat_swap)
                    if st.sub_by_idx.get(lod, {}).get(idx) != fp_l:
                        ok_all = False
                        break
                if ok_all:
                    consistent = True
                    break

            if not consistent:
                missing_items.append(f"{base} inconsistent LOD submesh index for {spec.src_base} (lods={lods})")
            else:
                for lod in lods:
                    checked_submeshes += 1
                    lod_counts[lod] = lod_counts.get(lod, 0) + 1

    if bad_materials:
        print(f"[FAIL] Missing materials not found in loaded BRFs: {sorted(bad_materials)}")
        return False
    print(f"[OK] 100% of injected submesh materials exist in ACAN's loaded BRFs")

    if missing_items:
        print(f"[FAIL] {len(missing_items)} missing/inconsistent submesh attachments! First 10:")
        for msg in missing_items[:10]:
            print(f"  - {msg}")
        return False

    print(f"[OK] All 555 body armors (548 bases), 14 hand armors (28 L/R bases)"
          + (", 12 veils, 22 bracelets, 29 capes" if include_extras else "")
          + f" verified: {checked_submeshes} total submeshes across LODs {lod_counts}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inject native Warband 1.158 multimesh limbs & accessories into ACAN BRFs."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--inplace",
        action="store_true",
        default=True,
        help="Inject submeshes directly into the 19 target BRFs (default; zero cross-BRF risk).",
    )
    mode.add_argument(
        "--separate",
        action="store_true",
        help="Write standalone acan_1158_limbs_{male,female,extras}.brf files instead of patching in-place.",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Run strict binary validation across all 108 BRFs (if passed alone, validates without writing).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned additions and size deltas without modifying any files.",
    )
    parser.add_argument(
        "--no-extras",
        action="store_true",
        help="Skip optional static cosmetic extras (veils hair_1, bracelets, capes).",
    )
    parser.add_argument(
        "--hand-material",
        default="skin",
        help="Material for cloned m_handL/m_handR meshes (default: 'skin' — unskinned faceshader_high_specular; "
             "pass e.g. 'skin_mesh' to swap material bytes).",
    )
    parser.add_argument(
        "--resource-dir",
        default=DEFAULT_RESOURCE_DIR,
        help=f"Path to ACAN Resource directory (default: {DEFAULT_RESOURCE_DIR}).",
    )
    parser.add_argument(
        "--module-ini",
        default=DEFAULT_MODULE_INI,
        help=f"Path to module.ini for material validation (default: {DEFAULT_MODULE_INI}).",
    )
    parser.add_argument(
        "--out-dir",
        default=None,
        help="Output directory for --separate mode (default: --resource-dir).",
    )

    args = parser.parse_args()
    include_extras = not args.no_extras

    # Validate-only mode when --validate is passed explicitly without --separate/--dry-run
    # (Detect if user passed ONLY --validate)
    validate_only = args.validate and ("--inplace" not in sys.argv) and (not args.separate) and (not args.dry_run)
    if validate_only:
        ok = validate_all(args.resource_dir, args.module_ini, args.hand_material, include_extras)
        return 0 if ok else 1

    print(f"Scanning all BRFs in {args.resource_dir} ...")
    brfs, mesh_registry, source_meshes, _ = scan_all_brfs(args.resource_dir)
    specs, target_bases = build_attachment_specs(
        hand_material=args.hand_material,
        include_extras=include_extras,
    )
    states = collect_base_states(target_bases, mesh_registry)
    planned_by_brf, skipped_present = plan_injections(specs, states, mesh_registry, source_meshes)

    total_new_meshes = sum(len(v) for v in planned_by_brf.values())
    total_new_bytes = sum(len(b) for v in planned_by_brf.values() for _, _, b in v)

    cat_counts: Dict[str, int] = {}
    for v in planned_by_brf.values():
        for cat, _, _ in v:
            cat_counts[cat] = cat_counts.get(cat, 0) + 1

    print(
        f"Plan: {total_new_meshes} new submeshes (+{total_new_bytes / (1024*1024):.2f} MB), "
        f"{skipped_present} already-present submeshes skipped (idempotent)."
    )
    if cat_counts:
        print("  By category:", ", ".join(f"{k}={v}" for k, v in sorted(cat_counts.items())))

    if args.dry_run:
        for fn in sorted(planned_by_brf):
            added_b = sum(len(b) for _, _, b in planned_by_brf[fn])
            orig_b = brfs[fn].raw_size
            print(
                f"  [DRY-RUN] {fn:30s}: +{len(planned_by_brf[fn]):4d} meshes  "
                f"{orig_b/1e6:6.2f} MB -> {(orig_b+added_b)/1e6:6.2f} MB (+{added_b/1e6:5.2f} MB)"
            )
        return 0

    if args.separate:
        out_dir = args.out_dir or args.resource_dir
        buckets: Dict[str, List[bytes]] = {
            "acan_1158_limbs_male.brf": [],
            "acan_1158_limbs_female.brf": [],
            "acan_1158_limbs_extras.brf": [],
        }
        for fn in sorted(planned_by_brf):
            for cat, _name, blob in planned_by_brf[fn]:
                if cat == "male":
                    buckets["acan_1158_limbs_male.brf"].append(blob)
                elif cat == "female":
                    buckets["acan_1158_limbs_female.brf"].append(blob)
                else:
                    buckets["acan_1158_limbs_extras.brf"].append(blob)
        for out_fn, blobs in buckets.items():
            out_p = os.path.join(out_dir, out_fn)
            sz = write_standalone_brf(out_p, blobs)
            print(f"  [WROTE] {out_p}: {len(blobs)} meshes ({sz / (1024*1024):.2f} MB)")
    else:
        # --inplace mode
        if total_new_meshes == 0:
            print("All 19 target BRFs are already up to date (0 files modified).")
        else:
            for fn in sorted(planned_by_brf):
                brf = brfs[fn]
                blobs = [blob for _, _, blob in planned_by_brf[fn]]
                orig_sz = brf.raw_size
                new_sz = write_brf_with_appended_meshes(brf, blobs)
                print(
                    f"  [UPDATED] {fn:30s}: +{len(blobs):4d} meshes  "
                    f"{orig_sz/1e6:6.2f} MB -> {new_sz/1e6:6.2f} MB (+{(new_sz-orig_sz)/1e6:5.2f} MB)"
                )

    # Always run strict post-write validation
    ok = validate_all(args.resource_dir, args.module_ini, args.hand_material, include_extras)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
