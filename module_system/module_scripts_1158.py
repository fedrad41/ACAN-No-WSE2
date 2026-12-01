# -*- coding: utf-8 -*-
# Warband 1.158 Compatibility Scripts for Aut Caesar Aut Nihil (No-WSE2)
# Imported and concatenated into module_scripts.py as `scripts_1158`.

from __future__ import absolute_import
from header_common import *
from header_operations import *
from header_items import *
from header_troops import tf_guarantee_polearm, tf_hero
from module_constants import *
from module_items import items as _acan_items
from module_troops import troops as _acan_troops


# Exact vanilla Mount & Blade: Warband 1.158 cumulative XP table (levels 1..62)
_WARBAND_1158_LEVEL_XP = (
    0,          # Level 1
    600,        # Level 2
    1360,       # Level 3
    2296,       # Level 4
    3426,       # Level 5
    4768,       # Level 6
    6345,       # Level 7
    8179,       # Level 8
    10297,      # Level 9
    13010,      # Level 10
    16161,      # Level 11
    19806,      # Level 12
    24007,      # Level 13
    28832,      # Level 14
    34362,      # Level 15
    40682,      # Level 16
    47892,      # Level 17
    56103,      # Level 18
    65441,      # Level 19
    77233,      # Level 20
    90809,      # Level 21
    106425,     # Level 22
    124371,     # Level 23
    144981,     # Level 24
    168636,     # Level 25
    195769,     # Level 26
    226879,     # Level 27
    262533,     # Level 28
    303381,     # Level 29
    350164,     # Level 30
    412091,     # Level 31
    484440,     # Level 32
    568974,     # Level 33
    667638,     # Level 34
    782877,     # Level 35
    917424,     # Level 36
    1074494,    # Level 37
    1257843,    # Level 38
    1471851,    # Level 39
    1721626,    # Level 40
    2070551,    # Level 41
    2489361,    # Level 42
    2992033,    # Level 43
    3595340,    # Level 44
    4319408,    # Level 45
    5188389,    # Level 46
    6231267,    # Level 47
    7482821,    # Level 48
    8984785,    # Level 49
    11236531,   # Level 50
    14051314,   # Level 51
    17569892,   # Level 52
    21968215,   # Level 53
    27466219,   # Level 54
    34338823,   # Level 55
    42929679,   # Level 56
    53668349,   # Level 57
    67091786,   # Level 58
    83871183,   # Level 59
    160204600,  # Level 60
    320304600,  # Level 61
    644046000,  # Level 62 (functional cap before 32-bit overflow at level 63)
)

_ARMOR_ITEM_TYPES = (
    itp_type_head_armor,
    itp_type_body_armor,
    itp_type_foot_armor,
    itp_type_hand_armor,
)


def _build_init_item_stats_scripts(chunk_size=250):
    """Generate chunked init_item_stats_1158_part_N scripts + master init_item_stats_1158.

    Only emits (item_set_slot, ...) for non-zero values so startup is fast and every
    generated script stays well below Warband 1.158 script size limits.
    """
    part_scripts = []
    part_names = []

    total = len(_acan_items)
    part_idx = 0
    for start in range(0, total, chunk_size):
        end = min(start + chunk_size, total)
        ops = []
        for idx in range(start, end):
            item = _acan_items[idx]
            flags = item[3]
            itype = flags & 0xFF
            caps = item[4]
            stats = item[6]
            imodbits = item[7]
            facs = item[9] if len(item) > 9 else ()

            diff = get_difficulty(stats)
            h_arm = get_head_armor(stats)
            b_arm = get_body_armor(stats)
            l_arm = get_leg_armor(stats)            # shared bitfield with accuracy
            hp = get_hit_points(stats) & 0x3FF      # 10-bit field (matches compiler.py:70)
            wlen = get_weapon_length(stats)         # shared bitfield with shield_width
            spd = get_speed_rating(stats)           # shared bitfield with horse_maneuver
            mspd = get_missile_speed(stats)         # shared bitfield with shield_height, horse_speed
            ammo = get_max_ammo(stats)

            raw_thrust = get_thrust_damage(stats)
            t_dmg = raw_thrust & 0xFF               # shared bitfield with horse_charge
            t_type = (raw_thrust >> 8) & 0x3        # cut=0, pierce=1, blunt=2

            raw_swing = get_swing_damage(stats)
            s_dmg = raw_swing & 0xFF
            s_type = (raw_swing >> 8) & 0x3         # cut=0, pierce=1, blunt=2

            prop_mask = 0
            if flags & itp_unique:
                prop_mask |= itp1158_unique
            if flags & itp_merchandise:
                prop_mask |= itp1158_merchandise
            if flags & itp_cant_reload_on_horseback:
                prop_mask |= itp1158_cant_reload_on_horseback
            if flags & itp_two_handed:
                prop_mask |= itp1158_two_handed
            if (flags & itp_replaces_helm) and itype == itp_type_body_armor:
                prop_mask |= itp1158_replaces_helm
            if flags & itp_penalty_with_shield:
                prop_mask |= itp1158_penalty_with_shield
            if flags & itp_cant_use_on_horseback:
                prop_mask |= itp1158_cant_use_on_horseback
            if flags & itp_civilian:
                prop_mask |= itp1158_civilian
            if (flags & itp_couchable) and itype not in _ARMOR_ITEM_TYPES:
                prop_mask |= itp1158_couchable
            if flags & itp_cant_reload_while_moving_mounted:
                prop_mask |= itp1158_cant_reload_while_moving_mounted
            if itype == itp_type_body_armor:
                prop_mask |= itp1158_type_body_armor
            if itype == itp_type_head_armor:
                prop_mask |= itp1158_type_head_armor

            cap_mask = caps & 0x3FFFFFFF
            imod_lo = imodbits & 0x3FFFFFFF
            imod_hi = (imodbits >> 30) & 0x3FFFFFFF

            f0 = 0
            f1 = 0
            f2 = 0
            for f in facs:
                fid = int(f) & 0xFFFFFFFF
                if 0 <= fid < 30:
                    f0 |= (1 << fid)
                elif 30 <= fid < 60:
                    f1 |= (1 << (fid - 30))
                elif 60 <= fid < 90:
                    f2 |= (1 << (fid - 60))

            if diff:
                ops.append((item_set_slot, idx, slot_item_1158_difficulty, diff))
            if h_arm:
                ops.append((item_set_slot, idx, slot_item_1158_head_armor, h_arm))
            if b_arm:
                ops.append((item_set_slot, idx, slot_item_1158_body_armor, b_arm))
            if l_arm:
                ops.append((item_set_slot, idx, slot_item_1158_leg_armor, l_arm))
            if hp:
                ops.append((item_set_slot, idx, slot_item_1158_hit_points, hp))
            if wlen:
                ops.append((item_set_slot, idx, slot_item_1158_weapon_length, wlen))
            if spd:
                ops.append((item_set_slot, idx, slot_item_1158_speed_rating, spd))
            if mspd:
                ops.append((item_set_slot, idx, slot_item_1158_missile_speed, mspd))
            if ammo:
                ops.append((item_set_slot, idx, slot_item_1158_max_ammo, ammo))
            if t_dmg:
                ops.append((item_set_slot, idx, slot_item_1158_thrust_damage, t_dmg))
            if t_type:
                ops.append((item_set_slot, idx, slot_item_1158_thrust_damage_type, t_type))
            if s_dmg:
                ops.append((item_set_slot, idx, slot_item_1158_swing_damage, s_dmg))
            if s_type:
                ops.append((item_set_slot, idx, slot_item_1158_swing_damage_type, s_type))
            if prop_mask:
                ops.append((item_set_slot, idx, slot_item_1158_prop_mask, prop_mask))
            if cap_mask:
                ops.append((item_set_slot, idx, slot_item_1158_cap_mask, cap_mask))
            if imod_lo:
                ops.append((item_set_slot, idx, slot_item_1158_imodbits_lo, imod_lo))
            if imod_hi:
                ops.append((item_set_slot, idx, slot_item_1158_imodbits_hi, imod_hi))
            if f0:
                ops.append((item_set_slot, idx, slot_item_1158_factions_0, f0))
            if f1:
                ops.append((item_set_slot, idx, slot_item_1158_factions_1, f1))
            if f2:
                ops.append((item_set_slot, idx, slot_item_1158_factions_2, f2))

        pname = "init_item_stats_1158_part_%d" % part_idx
        part_names.append(pname)
        part_scripts.append((pname, ops))
        part_idx += 1

    master_ops = [(call_script, "script_" + pname) for pname in part_names]
    master_ops.append((call_script, "script_init_troop_polearms_1158"))
    master_ops.append((troop_set_slot, "trp_global_variables", g_1158_item_stats_inited, 1))
    return [("init_item_stats_1158", master_ops)] + part_scripts


def _build_init_troop_polearms_script():
    """Generate init_troop_polearms_1158 for Warband 1.158 tf_guarantee_polearm enforcement.

    Warband 1.158 ignores the 1.168/VC tf_guarantee_polearm (0x08000000) troop flag.
    For every non-hero troop with tf_guarantee_polearm and at least one itp_type_polearm
    item in its inventory, store the first polearm item ID in slot_troop_1158_polearm so
    ti_on_agent_spawn can guarantee it is equipped.
    """
    ops = []
    num_items = len(_acan_items)
    for trp in _acan_troops:
        flags = trp[3]
        if not (flags & tf_guarantee_polearm):
            continue
        if flags & tf_hero:
            continue
        first_polearm = None
        for entry in trp[7]:
            item_id = entry[0] if isinstance(entry, (tuple, list)) else entry
            if isinstance(item_id, int) and 0 <= item_id < num_items:
                if (_acan_items[item_id][3] & 0xFF) == itp_type_polearm:
                    first_polearm = _acan_items[item_id][0]
                    break
        if first_polearm is not None:
            ops.append((troop_set_slot, "trp_" + trp[0], slot_troop_1158_polearm, "itm_" + first_polearm))
    return ("init_troop_polearms_1158", ops)


def _build_level_boundary_ops():
    """Generate clean Warband 1.158 level XP lookup operations (input param 1 = level, output reg0 = XP)."""
    ops = [
        (store_script_param, ":level", 1),
        (assign, reg0, 0),
    ]

    def _emit_range(lo_lvl, hi_lvl):
        block = []
        for idx, lvl in enumerate(range(lo_lvl, hi_lvl + 1)):
            block.append((try_begin,) if idx == 0 else (else_try,))
            block.append((eq, ":level", lvl))
            block.append((assign, reg0, _WARBAND_1158_LEVEL_XP[lvl - 1]))
        block.append((try_end,))
        return block

    ops.extend([
        (try_begin,),
        (le, ":level", 1),
        (assign, reg0, 0),
        (else_try,),
        (ge, ":level", 62),
        (assign, reg0, _WARBAND_1158_LEVEL_XP[61]),
        (else_try,),
        (le, ":level", 21),
    ])
    ops.extend(_emit_range(2, 21))
    ops.extend([
        (else_try,),
        (le, ":level", 41),
    ])
    ops.extend(_emit_range(22, 41))
    ops.extend([
        (else_try,),
    ])
    ops.extend(_emit_range(42, 61))
    ops.append((try_end,))
    return ops


scripts_1158 = _build_init_item_stats_scripts() + [_build_init_troop_polearms_script()] + [

    # script_item_has_property_1158
    # Non-failing replacement for (item_has_property, <item_id>, <prop>).
    # Input:  param1 = item_id, param2 = itp1158_* bitmask (one or more OR'd bits)
    # Output: reg0 = 1 if ALL bits in param2 are set on item, 0 otherwise.
    ("item_has_property_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":prop_bits", 2),
        (assign, reg0, 0),
        (try_begin),
            (ge, ":item_id", 0),
            (item_get_slot, ":mask", ":item_id", slot_item_1158_prop_mask),
            (val_and, ":mask", ":prop_bits"),
            (eq, ":mask", ":prop_bits"),
            (assign, reg0, 1),
        (try_end),
    ]),

    # script_cf_item_has_property_1158
    # Can-fail positive check for (item_has_property, <item_id>, <prop>). Preserves reg0.
    # Input:  param1 = item_id, param2 = itp1158_* bitmask
    # Fails if item does not have all bits in param2 set.
    ("cf_item_has_property_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":prop_bits", 2),
        (ge, ":item_id", 0),
        (item_get_slot, ":mask", ":item_id", slot_item_1158_prop_mask),
        (val_and, ":mask", ":prop_bits"),
        (eq, ":mask", ":prop_bits"),
    ]),

    # script_item_has_capability_1158
    # Non-failing replacement for (item_has_capability, <item_id>, <cap>).
    # Input:  param1 = item_id, param2 = capability bitmask (lower 30 bits, e.g. itcf_thrust_polearm)
    # Output: reg0 = 1 if ALL bits in param2 are set on item, 0 otherwise.
    ("item_has_capability_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":cap_bits", 2),
        (assign, reg0, 0),
        (try_begin),
            (ge, ":item_id", 0),
            (item_get_slot, ":mask", ":item_id", slot_item_1158_cap_mask),
            (val_and, ":mask", ":cap_bits"),
            (eq, ":mask", ":cap_bits"),
            (assign, reg0, 1),
        (try_end),
    ]),

    # script_cf_item_has_capability_1158
    # Can-fail positive check for (item_has_capability, <item_id>, <cap>). Preserves reg0.
    # Input:  param1 = item_id, param2 = capability bitmask (lower 30 bits, e.g. itcf_thrust_polearm)
    ("cf_item_has_capability_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":cap_bits", 2),
        (ge, ":item_id", 0),
        (item_get_slot, ":mask", ":item_id", slot_item_1158_cap_mask),
        (val_and, ":mask", ":cap_bits"),
        (eq, ":mask", ":cap_bits"),
    ]),

    # script_item_has_modifier_1158
    # Non-failing replacement for (item_has_modifier, <item_id>, <imod_no>).
    # Input:  param1 = item_id, param2 = imod_* index (0..42)
    # Output: reg0 = 1 if modifier bit is enabled on item, 0 otherwise.
    ("item_has_modifier_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":imod_no", 2),
        (assign, reg0, 0),
        (try_begin),
            (ge, ":item_id", 0),
            (ge, ":imod_no", 0),
            (try_begin),
                (lt, ":imod_no", 30),
                (item_get_slot, ":mask", ":item_id", slot_item_1158_imodbits_lo),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":imod_no"),
                (val_and, ":mask", ":bit"),
                (gt, ":mask", 0),
                (assign, reg0, 1),
            (else_try),
                (lt, ":imod_no", 60),
                (item_get_slot, ":mask", ":item_id", slot_item_1158_imodbits_hi),
                (store_sub, ":shift", ":imod_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":mask", ":bit"),
                (gt, ":mask", 0),
                (assign, reg0, 1),
            (try_end),
        (try_end),
    ]),

    # script_cf_item_has_modifier_1158
    # Can-fail positive check for (item_has_modifier, <item_id>, <imod_no>). Preserves reg0.
    ("cf_item_has_modifier_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":imod_no", 2),
        (assign, ":ok", 0),
        (try_begin),
            (ge, ":item_id", 0),
            (ge, ":imod_no", 0),
            (try_begin),
                (lt, ":imod_no", 30),
                (item_get_slot, ":mask", ":item_id", slot_item_1158_imodbits_lo),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":imod_no"),
                (val_and, ":mask", ":bit"),
                (gt, ":mask", 0),
                (assign, ":ok", 1),
            (else_try),
                (lt, ":imod_no", 60),
                (item_get_slot, ":mask", ":item_id", slot_item_1158_imodbits_hi),
                (store_sub, ":shift", ":imod_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":mask", ":bit"),
                (gt, ":mask", 0),
                (assign, ":ok", 1),
            (try_end),
        (try_end),
        (eq, ":ok", 1),
    ]),

    # script_item_has_faction_1158
    # Non-failing replacement for (item_has_faction, <item_id>, <faction_no>).
    # Matches Warband 1.161+ semantics: an item with NO factions assigned is available to ALL factions (returns 1).
    # Input:  param1 = item_id, param2 = faction_no (0..89)
    # Output: reg0 = 1 if item is available to faction_no, 0 otherwise.
    ("item_has_faction_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":faction_no", 2),
        (assign, reg0, 0),
        (try_begin),
            (ge, ":item_id", 0),
            (ge, ":faction_no", 0),
            (item_get_slot, ":f0", ":item_id", slot_item_1158_factions_0),
            (item_get_slot, ":f1", ":item_id", slot_item_1158_factions_1),
            (item_get_slot, ":f2", ":item_id", slot_item_1158_factions_2),
            (try_begin),
                (eq, ":f0", 0),
                (eq, ":f1", 0),
                (eq, ":f2", 0),
                (assign, reg0, 1),
            (else_try),
                (lt, ":faction_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":faction_no"),
                (val_and, ":f0", ":bit"),
                (gt, ":f0", 0),
                (assign, reg0, 1),
            (else_try),
                (lt, ":faction_no", 60),
                (store_sub, ":shift", ":faction_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":f1", ":bit"),
                (gt, ":f1", 0),
                (assign, reg0, 1),
            (else_try),
                (lt, ":faction_no", 90),
                (store_sub, ":shift", ":faction_no", 60),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":f2", ":bit"),
                (gt, ":f2", 0),
                (assign, reg0, 1),
            (try_end),
        (try_end),
    ]),

    # script_cf_item_has_faction_1158
    # Can-fail positive check for (item_has_faction, <item_id>, <faction_no>). Preserves reg0.
    # Matches Warband 1.161+ semantics: an item with NO factions assigned succeeds for ALL factions.
    ("cf_item_has_faction_1158", [
        (store_script_param, ":item_id", 1),
        (store_script_param, ":faction_no", 2),
        (assign, ":ok", 0),
        (try_begin),
            (ge, ":item_id", 0),
            (ge, ":faction_no", 0),
            (item_get_slot, ":f0", ":item_id", slot_item_1158_factions_0),
            (item_get_slot, ":f1", ":item_id", slot_item_1158_factions_1),
            (item_get_slot, ":f2", ":item_id", slot_item_1158_factions_2),
            (try_begin),
                (eq, ":f0", 0),
                (eq, ":f1", 0),
                (eq, ":f2", 0),
                (assign, ":ok", 1),
            (else_try),
                (lt, ":faction_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":faction_no"),
                (val_and, ":f0", ":bit"),
                (gt, ":f0", 0),
                (assign, ":ok", 1),
            (else_try),
                (lt, ":faction_no", 60),
                (store_sub, ":shift", ":faction_no", 30),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":f1", ":bit"),
                (gt, ":f1", 0),
                (assign, ":ok", 1),
            (else_try),
                (lt, ":faction_no", 90),
                (store_sub, ":shift", ":faction_no", 60),
                (assign, ":bit", 1),
                (val_lshift, ":bit", ":shift"),
                (val_and, ":f2", ":bit"),
                (gt, ":f2", 0),
                (assign, ":ok", 1),
            (try_end),
        (try_end),
        (eq, ":ok", 1),
    ]),

    # script_agent_find_nearest_enemy_1158
    # Warband 1.158 replacement for agent_ai_get_num_cached_enemies / agent_ai_get_cached_enemy.
    # Uses pos60 and pos61 internally (preserves caller's pos0..pos59).
    # Input:  param1 = agent_no
    #         param2 = prefer_non_routing (0 = any alive human enemy; 1 = prefer slot_agent_is_running_away == 0, fallback to nearest routing enemy)
    # Output: reg0 = nearest enemy agent_id (-1 if none; respects prefer_non_routing with fallback)
    #         reg1 = nearest alive human enemy agent_id regardless of routing (-1 if none)
    #         reg2 = distance to reg0 in current fixed-point units (-1 if none)
    ("agent_find_nearest_enemy_1158", [
        (store_script_param, ":agent_no", 1),
        (store_script_param, ":prefer_non_routing", 2),
        (assign, reg0, -1),
        (assign, reg1, -1),
        (assign, reg2, -1),
        (try_begin),
            (agent_is_active, ":agent_no"),
            (agent_get_team, ":my_team", ":agent_no"),
            (agent_get_position, pos60, ":agent_no"),
            (assign, ":nearest_any", -1),
            (assign, ":nearest_any_dist", 999999999),
            (assign, ":nearest_non_routing", -1),
            (assign, ":nearest_non_routing_dist", 999999999),
            (try_for_agents, ":cand"),
                (neq, ":cand", ":agent_no"),
                (agent_is_alive, ":cand"),
                (agent_is_human, ":cand"),
                (agent_get_team, ":cand_team", ":cand"),
                (teams_are_enemies, ":my_team", ":cand_team"),
                (agent_get_position, pos61, ":cand"),
                (get_distance_between_positions, ":dist", pos60, pos61),
                (try_begin),
                    (lt, ":dist", ":nearest_any_dist"),
                    (assign, ":nearest_any_dist", ":dist"),
                    (assign, ":nearest_any", ":cand"),
                (try_end),
                (try_begin),
                    (eq, ":prefer_non_routing", 1),
                    (agent_slot_eq, ":cand", slot_agent_is_running_away, 0),
                    (lt, ":dist", ":nearest_non_routing_dist"),
                    (assign, ":nearest_non_routing_dist", ":dist"),
                    (assign, ":nearest_non_routing", ":cand"),
                (try_end),
            (try_end),
            (assign, reg1, ":nearest_any"),
            (try_begin),
                (eq, ":prefer_non_routing", 1),
                (ge, ":nearest_non_routing", 0),
                (assign, reg0, ":nearest_non_routing"),
                (assign, reg2, ":nearest_non_routing_dist"),
            (else_try),
                (ge, ":nearest_any", 0),
                (assign, reg0, ":nearest_any"),
                (assign, reg2, ":nearest_any_dist"),
            (try_end),
        (try_end),
    ]),

    # script_get_level_boundary_1158
    # Warband 1.158 replacement for (get_level_boundary, <dest>, <level_no>).
    # Input:  param1 = level_no (1..62; <=1 returns 0, >=62 returns 644046000)
    # Output: reg0 = cumulative XP required to reach level_no in vanilla Warband 1.158
    ("get_level_boundary_1158", _build_level_boundary_ops()),

    # script_agent_set_damage_modifier_1158
    # Convenience wrapper: calls agent_set_damage_modifier AND records value in slot_agent_1158_damage_modifier.
    # Input:  param1 = agent_no, param2 = modifier (percentage, 100 = default)
    ("agent_set_damage_modifier_1158", [
        (store_script_param, ":agent_no", 1),
        (store_script_param, ":modifier", 2),
        (try_begin),
            (agent_is_active, ":agent_no"),
            (agent_set_damage_modifier, ":agent_no", ":modifier"),
            (agent_set_slot, ":agent_no", slot_agent_1158_damage_modifier, ":modifier"),
        (try_end),
    ]),

    # script_agent_get_damage_modifier_1158
    # Warband 1.158 replacement for (agent_get_damage_modifier, <dest>, <agent_no>).
    # Reads slot_agent_1158_damage_modifier; returns 100 in reg0 when unset (<= 0).
    # Input:  param1 = agent_no
    # Output: reg0 = damage modifier percentage (default 100)
    ("agent_get_damage_modifier_1158", [
        (store_script_param, ":agent_no", 1),
        (assign, reg0, 100),
        (try_begin),
            (agent_is_active, ":agent_no"),
            (agent_get_slot, ":mod", ":agent_no", slot_agent_1158_damage_modifier),
            (gt, ":mod", 0),
            (assign, reg0, ":mod"),
        (try_end),
    ]),
]
