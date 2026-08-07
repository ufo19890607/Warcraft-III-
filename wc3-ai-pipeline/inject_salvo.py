#!/usr/bin/env python3
"""
inject_salvo.py - Ranged-force concentrated salvo (V18, custom whitelist)
Inject:
  - Salvo globals + functions
  - SalvoInit timer hook into main()
  - Independent trigger with configurable tick from ai_config.py
usage: inject_salvo.py <input.j> <output.j>
"""
import sys
import re
from ai_config import TICK_SALVO

def normalize_unit_id(raw_id):
    if not isinstance(raw_id, str):
        return None
    unit_id = raw_id.strip().strip("'").strip('"')
    if len(unit_id) != 4:
        return None
    return unit_id

def load_attack_priority_rules():
    try:
        from aiml_target_priority import get_attack_priority_rules
    except Exception as exc:
        raise RuntimeError('cannot import get_attack_priority_rules from aiml_target_priority.py') from exc

    raw_rules = get_attack_priority_rules()
    if not isinstance(raw_rules, list) or len(raw_rules) == 0:
        raise RuntimeError('attack priority config is empty')

    rules = []
    for idx, raw in enumerate(raw_rules, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f'invalid rule at index {idx}: must be dict')

        rule_type = str(raw.get('type', '')).strip().lower()
        if rule_type == 'hero_low_hp':
            if 'hp_threshold' not in raw or 'range_sq' not in raw:
                raise ValueError(f'invalid hero_low_hp rule at index {idx}: hp_threshold/range_sq required')
            hp_threshold = float(raw['hp_threshold'])
            range_sq = float(raw['range_sq'])
            if range_sq <= 0:
                raise ValueError(f'invalid hero_low_hp rule at index {idx}: range_sq must be > 0')
            rules.append({
                'type': 'hero_low_hp',
                'hp_threshold': hp_threshold,
                'range_sq': range_sq,
            })
        elif rule_type == 'unit':
            if 'id' not in raw or 'range_sq' not in raw:
                raise ValueError(f'invalid unit rule at index {idx}: id/range_sq required')
            unit_id = normalize_unit_id(raw['id'])
            if unit_id is None:
                raise ValueError(f'invalid unit rule at index {idx}: id must be 4-char rawcode')
            range_sq = float(raw['range_sq'])
            if range_sq <= 0:
                raise ValueError(f'invalid unit rule at index {idx}: range_sq must be > 0')
            rules.append({
                'type': 'unit',
                'id': unit_id,
                'range_sq': range_sq,
            })
        else:
            raise ValueError(f'unsupported rule type at index {idx}: {rule_type}')

    return rules

ATTACK_PRIORITY_RULES = load_attack_priority_rules()

def load_same_priority_status_policy():
    try:
        from aiml_target_priority import get_same_priority_status_policy
    except Exception as exc:
        raise RuntimeError('cannot import get_same_priority_status_policy from aiml_target_priority.py') from exc

    raw = get_same_priority_status_policy()
    if not isinstance(raw, dict):
        raise RuntimeError('same priority status policy must be dict')

    def _norm_buff_ids(key):
        vals = raw.get(key)
        if not isinstance(vals, list) or len(vals) == 0:
            raise RuntimeError(f'status policy {key} must be non-empty list')
        out = []
        for i, v in enumerate(vals, start=1):
            if not isinstance(v, str):
                raise RuntimeError(f'status policy {key}[{i}] must be string')
            bid = v.strip().strip("'").strip('"')
            if len(bid) != 4:
                raise RuntimeError(f'status policy {key}[{i}] must be 4-char rawcode')
            out.append(bid)
        return out

    ensnared_max_distance = float(raw.get('ensnared_max_distance', 800.0))
    if ensnared_max_distance <= 0:
        raise RuntimeError('status policy ensnared_max_distance must be > 0')

    return {
        'ensnared_buffs': _norm_buff_ids('ensnared_buffs'),
        'slowed_buffs': _norm_buff_ids('slowed_buffs'),
        'purged_buffs': _norm_buff_ids('purged_buffs'),
        'ensnared_max_distance': ensnared_max_distance,
        'ensnared_max_distance_sq': ensnared_max_distance * ensnared_max_distance,
    }

STATUS_POLICY = load_same_priority_status_policy()

# ---- Whitelist ----
RANGED_TROOPS = [
    # Human
    "'hrif'", "'hdhw'", "'hgry'", "'hgyr'",
    # Orc
    "'ohun'", "'otbk'", "'owyv'",
    # NE
    "'earc'", "'esen'", "'edry'", "'edot'",
    "'ehip'", "'ehpr'", "'efdr'",
    # UD
    "'ucry'", "'uabo'", "'uobs'", "'ufro'", "'ugar'", "'ugrm'",
]
RANGED_HEROES = [
    "'Hamg'", "'Hblm'",
    "'Ulic'",
    "'Emoo'", "'Ekee'",
    "'Nbrn'", "'Nfir'", "'Nngs'", "'Ntin'",
]
ALL_RANGED = RANGED_TROOPS + RANGED_HEROES
def build_is_ranged_troop():
    body = []
    body.append("function Trig_AIML_IsRangedTroop takes nothing returns boolean")
    body.append("    local unit u = GetFilterUnit()")
    body.append("    local integer t = GetUnitTypeId(u)")
    body.append("    local boolean ok = false")
    body.append("    if not IsUnitType(u, UNIT_TYPE_DEAD) then")
    first = True
    for tid in ALL_RANGED:
        kw = "if" if first else "elseif"
        body.append(f"        {kw} t == {tid} then")
        body.append(f"            set ok = true")
        first = False
    body.append("        endif")
    body.append("    endif")
    body.append("    if ok then")
    body.append("        if GetOwningPlayer(u) != udg_aiml_SalvoOwnerPlayer then")
    body.append("            set ok = false")
    body.append("        endif")
    body.append("    endif")
    body.append("    set u = null")
    body.append("    return ok")
    body.append("endfunction")
    return "\n".join(body)

def build_priority_pick_functions():
    def _cond_for_buffs(var_name, buff_ids):
        return " or ".join([f"GetUnitAbilityLevel({var_name}, '{bid}') > 0" for bid in buff_ids])

    ensnared_cond = _cond_for_buffs("u", STATUS_POLICY['ensnared_buffs'])
    slowed_cond = _cond_for_buffs("u", STATUS_POLICY['slowed_buffs'])
    purged_cond = _cond_for_buffs("u", STATUS_POLICY['purged_buffs'])
    ensnared_pick_cond = _cond_for_buffs("picked", STATUS_POLICY['ensnared_buffs'])
    slowed_pick_cond = _cond_for_buffs("picked", STATUS_POLICY['slowed_buffs'])
    purged_pick_cond = _cond_for_buffs("picked", STATUS_POLICY['purged_buffs'])
    ensnared_max_d2 = STATUS_POLICY['ensnared_max_distance_sq']

    lines = []
    lines.append("function Trig_AIML_HasBlademaster takes nothing returns boolean")
    lines.append("    local group g = CreateGroup()")
    lines.append("    local unit u")
    lines.append("    call GroupEnumUnitsOfPlayer(g, udg_aiml_SalvoOwnerPlayer, null)")
    lines.append("    loop")
    lines.append("        set u = FirstOfGroup(g)")
    lines.append("        exitwhen u == null")
    lines.append("        if not IsUnitDeadBJ(u) and GetUnitTypeId(u) == 'Obla' then")
    lines.append("            call DestroyGroup(g)")
    lines.append("            set g = null")
    lines.append("            return true")
    lines.append("        endif")
    lines.append("        call GroupRemoveUnit(g, u)")
    lines.append("    endloop")
    lines.append("    call DestroyGroup(g)")
    lines.append("    set g = null")
    lines.append("    return false")
    lines.append("endfunction")
    lines.append("")
    lines.append("function Trig_AIML_SalvoPriorityDebuffScore takes unit u, unit refTarget returns integer")
    lines.append("    local real dx")
    lines.append("    local real dy")
    lines.append("    local real d2")
    lines.append("    if u == null then")
    lines.append("        return 0")
    lines.append("    endif")
    lines.append(f"    if {ensnared_cond} then")
    lines.append("        if refTarget == null then")
    lines.append("            return 3")
    lines.append("        endif")
    lines.append("        set dx = GetUnitX(u) - GetUnitX(refTarget)")
    lines.append("        set dy = GetUnitY(u) - GetUnitY(refTarget)")
    lines.append("        set d2 = dx * dx + dy * dy")
    lines.append(f"        if d2 <= {ensnared_max_d2:.1f} then")
    lines.append("            return 3")
    lines.append("        endif")
    lines.append("    endif")
    lines.append(f"    if {slowed_cond} then")
    lines.append("        return 2")
    lines.append("    endif")
    lines.append(f"    if {purged_cond} then")
    lines.append("        return 1")
    lines.append("    endif")
    lines.append("    return 0")
    lines.append("endfunction")
    lines.append("")
    lines.append("function Trig_AIML_SalvoDebugPick takes unit picked returns nothing")
    lines.append("    local string ens = \"No\"")
    lines.append("    local string slw = \"No\"")
    lines.append("    local string prg = \"No\"")
    lines.append("    if not udg_aiml_DebugMode then")
    lines.append("        return")
    lines.append("    endif")
    lines.append("    if udg_RoundNo == 1 then")
    lines.append("        return")
    lines.append("    endif")
    lines.append("    if picked == null then")
    lines.append("        call DisplayTextToForce(GetPlayersAll(), \"[SALVO-PICK] Target=null\")")
    lines.append("        return")
    lines.append("    endif")
    lines.append(f"    if {ensnared_pick_cond} then")
    lines.append("        set ens = \"Yes\"")
    lines.append("    endif")
    lines.append(f"    if {slowed_pick_cond} then")
    lines.append("        set slw = \"Yes\"")
    lines.append("    endif")
    lines.append(f"    if {purged_pick_cond} then")
    lines.append("        set prg = \"Yes\"")
    lines.append("    endif")
    lines.append("    call DisplayTextToForce(GetPlayersAll(), \"[SALVO-PICK] Target=\" + GetUnitName(picked) + \", Ensnared=\" + ens + \", Slowed=\" + slw + \", Purged=\" + prg)")
    lines.append("endfunction")
    lines.append("")
    lines.append("function Trig_AIML_PickSalvoTargetByPriority takes nothing returns unit")
    lines.append("    local group g = CreateGroup()")
    lines.append("    local unit u")
    lines.append("    local real dx")
    lines.append("    local real dy")
    lines.append("    local real d2")
    lines.append("    local real hp")
    lines.append("    local integer uid")
    lines.append("    local integer debuffScore")

    for idx, rule in enumerate(ATTACK_PRIORITY_RULES, start=1):
        lines.append(f"    local unit priTarget_{idx} = null")
        lines.append(f"    local integer priDebuffScore_{idx} = -1")
        if rule["type"] == "hero_low_hp":
            lines.append(f"    local real priHeroHp_{idx} = 999999.0")

    lines.append("    call GroupEnumUnitsOfPlayer(g, udg_aiml_SalvoEnemyPlayer, Filter(function Trig_AIML_IsValidSalvoTarget))")
    lines.append("    loop")
    lines.append("        set u = FirstOfGroup(g)")
    lines.append("        exitwhen u == null")
    lines.append("        if not IsUnitDeadBJ(u) and GetUnitAbilityLevel(u, 'Bvul') == 0 then")
    lines.append("            set dx = GetUnitX(u) - udg_aiml_SalvoCentroidX")
    lines.append("            set dy = GetUnitY(u) - udg_aiml_SalvoCentroidY")
    lines.append("            set d2 = dx * dx + dy * dy")
    lines.append("            set uid = GetUnitTypeId(u)")
    lines.append("            set hp = GetUnitState(u, UNIT_STATE_LIFE)")

    for idx, rule in enumerate(ATTACK_PRIORITY_RULES, start=1):
        if rule["type"] == "hero_low_hp":
            lines.append(
                f"            if IsUnitType(u, UNIT_TYPE_HERO) and d2 < {rule['range_sq']:.1f} and hp < {rule['hp_threshold']:.1f} then"
            )
            lines.append(f"                set debuffScore = Trig_AIML_SalvoPriorityDebuffScore(u, priTarget_{idx})")
            lines.append(
                f"                if priTarget_{idx} == null or debuffScore > priDebuffScore_{idx} or (debuffScore == priDebuffScore_{idx} and hp < priHeroHp_{idx}) then"
            )
            lines.append(f"                    set priHeroHp_{idx} = hp")
            lines.append(f"                    set priDebuffScore_{idx} = debuffScore")
            lines.append(f"                    set priTarget_{idx} = u")
            lines.append("                endif")
            lines.append("            endif")
        else:
            lines.append(
                f"            if d2 < {rule['range_sq']:.1f} and uid == '{rule['id']}' then"
            )
            lines.append(f"                set debuffScore = Trig_AIML_SalvoPriorityDebuffScore(u, priTarget_{idx})")
            lines.append(
                f"                if priTarget_{idx} == null or debuffScore > priDebuffScore_{idx} then"
            )
            lines.append(f"                    set priDebuffScore_{idx} = debuffScore")
            lines.append(f"                    set priTarget_{idx} = u")
            lines.append("                endif")
            lines.append("            endif")

    lines.append("        endif")
    lines.append("        call GroupRemoveUnit(g, u)")
    lines.append("    endloop")
    lines.append("    call DestroyGroup(g)")
    lines.append("    set g = null")

    for idx, _ in enumerate(ATTACK_PRIORITY_RULES, start=1):
        lines.append(f"    if priTarget_{idx} != null then")
        lines.append(f"        call Trig_AIML_SalvoDebugPick(priTarget_{idx})")
        lines.append(f"        return priTarget_{idx}")
        lines.append("    endif")

    lines.append("    set u = Trig_AIML_PickSalvoTarget()")
    lines.append("    call Trig_AIML_SalvoDebugPick(u)")
    lines.append("    return u")
    lines.append("endfunction")
    return "\n".join(lines)


SALVO_GLOBALS = """    // [AIML-SALVO] state (V18, custom whitelist)
    unit    udg_aiml_FocusTarget1 = null
    unit    udg_aiml_FocusTarget2 = null
    real    udg_aiml_SalvoMajorityRatio = 0.50
    integer udg_aiml_SalvoFrontRowCount = 4
    real    udg_aiml_SalvoMapRange = 99999.00
    group   udg_aiml_SalvoEnemyG = null
    group   udg_aiml_SalvoArmyG = null
    group   udg_aiml_SalvoRangedG = null
    integer udg_aiml_SalvoArmyCount = 0
    integer udg_aiml_SalvoRangedCount = 0
    integer udg_aiml_HeroFollowModulo = 5
    integer udg_aiml_HeroFollowStep = 0
    player  udg_aiml_SalvoOwnerPlayer = null
    player  udg_aiml_SalvoEnemyPlayer = null
    real    udg_aiml_SalvoCurEx = 0.00
    real    udg_aiml_SalvoCurEy = 0.00
    real    udg_aiml_SalvoCurMinD = 0.00
    real    udg_aiml_SalvoPrevD = 0.00
    real    udg_aiml_SalvoCurBestD = 0.00
    unit    udg_aiml_SalvoCurRoundBest = null
    real    udg_aiml_SalvoFrontMaxD = 0.00
    real    udg_aiml_SalvoBestHp = 0.00
    real    udg_aiml_SalvoBestHeroHp = 0.00
    unit    udg_aiml_SalvoPicked = null
    unit    udg_aiml_SalvoPickedHero = null
    boolean udg_aiml_DebugMode = false
    unit    udg_aiml_LastFireTarget = null
    // [V50] anti-kite: army centroid for BM follow distance check
    real    udg_aiml_SalvoCentroidX = 0.00
    real    udg_aiml_SalvoCentroidY = 0.00
    real    udg_aiml_SalvoCentSumX = 0.00
    real    udg_aiml_SalvoCentSumY = 0.00
    integer udg_aiml_SalvoCentCount = 0"""
SALVO_FUNCTIONS_TEMPLATE = """
//===========================================================================
// [AIML-SALVO] Ranged-force concentrated salvo (V18, custom whitelist)
//===========================================================================
__IS_RANGED_TROOP_PLACEHOLDER__
function Trig_AIML_IsArmyUnit takes nothing returns boolean
    local unit u = GetFilterUnit()
    local boolean ok = true
    if IsUnitType(u, UNIT_TYPE_DEAD) then
        set ok = false
    elseif IsUnitType(u, UNIT_TYPE_STRUCTURE) then
        set ok = false
    endif
    if ok then
        if GetOwningPlayer(u) != udg_aiml_SalvoOwnerPlayer then
            set ok = false
        endif
    endif
    set u = null
    return ok
endfunction
function Trig_AIML_IsValidSalvoTarget takes nothing returns boolean
    local unit u = GetFilterUnit()
    local boolean ok = true
    if IsUnitType(u, UNIT_TYPE_DEAD) then
        set ok = false
    elseif IsUnitType(u, UNIT_TYPE_STRUCTURE) then
        set ok = false
    endif
    if ok then
        if GetOwningPlayer(u) != udg_aiml_SalvoEnemyPlayer then
            set ok = false
        endif
    endif
    set u = null
    return ok
endfunction
function Trig_AIML_UpdateMinDistCB takes nothing returns nothing
    local unit a = GetEnumUnit()
    local real ax = GetUnitX(a)
    local real ay = GetUnitY(a)
    local real dx = ax - udg_aiml_SalvoCurEx
    local real dy = ay - udg_aiml_SalvoCurEy
    local real d = dx*dx + dy*dy
    if d < udg_aiml_SalvoCurMinD then
        set udg_aiml_SalvoCurMinD = d
    endif
    set a = null
endfunction
function Trig_AIML_MinDistSqToArmy takes real ex, real ey returns real
    set udg_aiml_SalvoCurEx = ex
    set udg_aiml_SalvoCurEy = ey
    set udg_aiml_SalvoCurMinD = 999999999.0
    call ForGroup(udg_aiml_SalvoArmyG, function Trig_AIML_UpdateMinDistCB)
    return udg_aiml_SalvoCurMinD
endfunction
function Trig_AIML_SelectRoundCB takes nothing returns nothing
    local unit u = GetEnumUnit()
    local real ex
    local real ey
    local real d
    if u == null then
        return
    endif
    set ex = GetUnitX(u)
    set ey = GetUnitY(u)
    set d = Trig_AIML_MinDistSqToArmy(ex, ey)
    if d > udg_aiml_SalvoPrevD then
        if d < udg_aiml_SalvoCurBestD then
            set udg_aiml_SalvoCurBestD = d
            set udg_aiml_SalvoCurRoundBest = u
        endif
    endif
    set u = null
endfunction
function Trig_AIML_PickPhase2CB takes nothing returns nothing
    local unit u = GetEnumUnit()
    local real ex
    local real ey
    local real d
    local real hp
    if u == null then
        return
    endif
    set ex = GetUnitX(u)
    set ey = GetUnitY(u)
    set d = Trig_AIML_MinDistSqToArmy(ex, ey)
    if d <= udg_aiml_SalvoFrontMaxD then
        set hp = GetWidgetLife(u)
        if IsUnitType(u, UNIT_TYPE_HERO) then
            if hp < udg_aiml_SalvoBestHeroHp then
                set udg_aiml_SalvoBestHeroHp = hp
                set udg_aiml_SalvoPickedHero = u
            endif
        else
            if hp < udg_aiml_SalvoBestHp then
                set udg_aiml_SalvoBestHp = hp
                set udg_aiml_SalvoPicked = u
            endif
        endif
    endif
    set u = null
endfunction
function Trig_AIML_PickSalvoTarget takes nothing returns unit
    local integer round
    local integer rowN = udg_aiml_SalvoFrontRowCount
    if udg_aiml_SalvoArmyCount == 0 then
        return null
    endif
    set udg_aiml_SalvoPrevD = -1.0
    set round = 0
    loop
        exitwhen round >= rowN
        set udg_aiml_SalvoCurBestD = 999999999.0
        set udg_aiml_SalvoCurRoundBest = null
        call ForGroup(udg_aiml_SalvoEnemyG, function Trig_AIML_SelectRoundCB)
        if udg_aiml_SalvoCurRoundBest == null then
            exitwhen true
        endif
        set udg_aiml_SalvoPrevD = udg_aiml_SalvoCurBestD
        set round = round + 1
    endloop
    set udg_aiml_SalvoFrontMaxD = udg_aiml_SalvoPrevD
    set udg_aiml_SalvoBestHp = 999999.0
    set udg_aiml_SalvoBestHeroHp = 999999.0
    set udg_aiml_SalvoPicked = null
    set udg_aiml_SalvoPickedHero = null
    call ForGroup(udg_aiml_SalvoEnemyG, function Trig_AIML_PickPhase2CB)
    if udg_aiml_SalvoPickedHero != null then
        return udg_aiml_SalvoPickedHero
    endif
    return udg_aiml_SalvoPicked
endfunction
__PRIORITY_PICK_FUNCTIONS__
function Trig_AIML_IssueAttackCB takes nothing returns nothing
    local unit u = GetEnumUnit()
    local unit target
    if GetPlayerId(udg_aiml_SalvoOwnerPlayer) == 0 then
        set target = udg_aiml_FocusTarget1
    else
        set target = udg_aiml_FocusTarget2
    endif
    if target == null then
        set u = null
        return
    endif
    if IsUnitType(target, UNIT_TYPE_DEAD) then
        set u = null
        return
    endif
    if u == null then
        return
    endif
    if IsUnitType(u, UNIT_TYPE_DEAD) then
        set u = null
        return
    endif
    if IsUnitType(u, UNIT_TYPE_HERO) then
        set u = null
        return
    endif
    call IssueTargetOrder(u, "smart", target)
    set u = null
endfunction

function Trig_AIML_IsFarseerHero takes nothing returns boolean
    local unit u = GetFilterUnit()
    local integer t = GetUnitTypeId(u)
    local boolean ok = false
    if not IsUnitType(u, UNIT_TYPE_DEAD) and GetOwningPlayer(u) == udg_aiml_SalvoOwnerPlayer then
        if t == 'Ofar' then
            set ok = true
        endif
    endif
    set u = null
    return ok
endfunction

function Trig_AIML_HeroFollowCB takes nothing returns nothing
    local unit u = GetEnumUnit()
    local unit target
    local integer oid
    if u == null then
        return
    endif
    if IsUnitType(u, UNIT_TYPE_DEAD) then
        set u = null
        return
    endif
    if GetPlayerId(udg_aiml_SalvoOwnerPlayer) == 0 then
        set target = udg_aiml_FocusTarget1
    else
        set target = udg_aiml_FocusTarget2
    endif
    if target == null then
        set u = null
        return
    endif
    if IsUnitType(target, UNIT_TYPE_DEAD) or GetOwningPlayer(target) != udg_aiml_SalvoEnemyPlayer then
        set u = null
        return
    endif
    set oid = GetUnitCurrentOrder(u)
    if oid == OrderId("spiritwolf") or oid == OrderId("chainlightning") then
        set u = null
        return
    endif
    call IssueTargetOrder(u, "attack", target)
    set u = null
endfunction

function Trig_AIML_HeroFollowTick takes nothing returns nothing
    local group g = CreateGroup()
    call GroupEnumUnitsOfPlayer(g, udg_aiml_SalvoOwnerPlayer, Filter(function Trig_AIML_IsFarseerHero))
    call ForGroup(g, function Trig_AIML_HeroFollowCB)
    call DestroyGroup(g)
    set g = null
endfunction
function Trig_AIML_RebuildGroupArmy takes nothing returns nothing
    call GroupClear(udg_aiml_SalvoArmyG)
    call GroupEnumUnitsOfPlayer(udg_aiml_SalvoArmyG, udg_aiml_SalvoOwnerPlayer, Filter(function Trig_AIML_IsArmyUnit))
    set udg_aiml_SalvoArmyCount = CountUnitsInGroup(udg_aiml_SalvoArmyG)
endfunction
function Trig_AIML_RebuildGroupRanged takes nothing returns nothing
    call GroupClear(udg_aiml_SalvoRangedG)
    call GroupEnumUnitsOfPlayer(udg_aiml_SalvoRangedG, udg_aiml_SalvoOwnerPlayer, Filter(function Trig_AIML_IsRangedTroop))
    set udg_aiml_SalvoRangedCount = CountUnitsInGroup(udg_aiml_SalvoRangedG)
endfunction
function Trig_AIML_RebuildGroupEnemy takes nothing returns nothing
    call GroupClear(udg_aiml_SalvoEnemyG)
    call GroupEnumUnitsOfPlayer(udg_aiml_SalvoEnemyG, udg_aiml_SalvoEnemyPlayer, Filter(function Trig_AIML_IsValidSalvoTarget))
endfunction
// [V50] callback: accumulate unit positions for centroid calc
function Trig_AIML_SalvoCentroidCB takes nothing returns nothing
    local unit u = GetEnumUnit()
    if not IsUnitType(u, UNIT_TYPE_DEAD) then
        set udg_aiml_SalvoCentSumX = udg_aiml_SalvoCentSumX + GetUnitX(u)
        set udg_aiml_SalvoCentSumY = udg_aiml_SalvoCentSumY + GetUnitY(u)
        set udg_aiml_SalvoCentCount = udg_aiml_SalvoCentCount + 1
    endif
    set u = null
endfunction
function Trig_AIML_SalvoCalcCentroid takes nothing returns nothing
    set udg_aiml_SalvoCentSumX = 0.00
    set udg_aiml_SalvoCentSumY = 0.00
    set udg_aiml_SalvoCentCount = 0
    call ForGroup(udg_aiml_SalvoArmyG, function Trig_AIML_SalvoCentroidCB)
    if udg_aiml_SalvoCentCount > 0 then
        set udg_aiml_SalvoCentroidX = udg_aiml_SalvoCentSumX / I2R(udg_aiml_SalvoCentCount)
        set udg_aiml_SalvoCentroidY = udg_aiml_SalvoCentSumY / I2R(udg_aiml_SalvoCentCount)
    endif
endfunction
function Trig_AIML_SalvoForPlayer takes player p, player ep, integer focusSlot returns nothing
    local unit picked
    local real bmtx
    local real bmty
    local real cdx
    local real cdy
    local real bmDistSq
    local boolean hasBm
    set udg_aiml_SalvoOwnerPlayer = p
    set udg_aiml_SalvoEnemyPlayer = ep
    call Trig_AIML_RebuildGroupArmy()
    if udg_aiml_SalvoArmyCount == 0 then
        return
    endif
    call Trig_AIML_RebuildGroupRanged()
    call Trig_AIML_SalvoCalcCentroid()
    if I2R(udg_aiml_SalvoRangedCount) < I2R(udg_aiml_SalvoArmyCount) * udg_aiml_SalvoMajorityRatio then
        if focusSlot == 1 then
            set udg_aiml_FocusTarget1 = null
        else
            set udg_aiml_FocusTarget2 = null
        endif
        return
    endif
    call Trig_AIML_RebuildGroupEnemy()
    if CountUnitsInGroup(udg_aiml_SalvoEnemyG) == 0 then
        return
    endif
    // If Blademaster exists, keep original Salvo logic.
    // If there is no Blademaster, use configured priority targeting.
    set hasBm = Trig_AIML_HasBlademaster()
    if hasBm then
        // [V49/V50] if Blademaster is in DASH/STRIKE, follow its target;
        // BUT only if BM target is within 800yd of army centroid (anti-kite)
        if udg_bm_Target1 != null and not IsUnitDeadBJ(udg_bm_Target1) and GetOwningPlayer(udg_bm_Target1) == ep then
            set bmtx = GetUnitX(udg_bm_Target1)
            set bmty = GetUnitY(udg_bm_Target1)
            set cdx = bmtx - udg_aiml_SalvoCentroidX
            set cdy = bmty - udg_aiml_SalvoCentroidY
            set bmDistSq = cdx * cdx + cdy * cdy
            if bmDistSq < 640000.0 then
                set picked = udg_bm_Target1
            else
                // BM target too far from army centroid (>800yd), don't follow - pick nearest front
                set picked = Trig_AIML_PickSalvoTarget()
            endif
        else
            set picked = Trig_AIML_PickSalvoTarget()
        endif
    else
        set picked = Trig_AIML_PickSalvoTargetByPriority()
    endif
    if picked == null then
        return
    endif
    if focusSlot == 1 then
        set udg_aiml_FocusTarget1 = picked
    else
        set udg_aiml_FocusTarget2 = picked
    endif
    call ForGroup(udg_aiml_SalvoRangedG, function Trig_AIML_IssueAttackCB)
    if udg_aiml_HeroFollowStep == 0 then
        call Trig_AIML_HeroFollowTick()
    endif
endfunction
function Trig_AIML_SalvoTick takes nothing returns nothing
    // [V50] Only process Computer players, never control human units
    if udg_aiml_HeroFollowModulo < 1 then
        set udg_aiml_HeroFollowModulo = 1
    endif
    set udg_aiml_HeroFollowStep = udg_aiml_HeroFollowStep + 1
    if udg_aiml_HeroFollowStep >= udg_aiml_HeroFollowModulo then
        set udg_aiml_HeroFollowStep = 0
    endif
    if GetPlayerController(Player(0)) == MAP_CONTROL_COMPUTER then
        call Trig_AIML_SalvoForPlayer(Player(0), Player(1), 1)
    endif
    if GetPlayerController(Player(1)) == MAP_CONTROL_COMPUTER then
        call Trig_AIML_SalvoForPlayer(Player(1), Player(0), 2)
    endif
endfunction
function Trig_AIML_SalvoInit takes nothing returns nothing
    local trigger t
    set udg_aiml_SalvoEnemyG = CreateGroup()
    set udg_aiml_SalvoArmyG = CreateGroup()
    set udg_aiml_SalvoRangedG = CreateGroup()
    set t = CreateTrigger()
    call TriggerRegisterTimerEvent(t, __TICK_SALVO__, true)
    call TriggerAddAction(t, function Trig_AIML_SalvoTick)
endfunction
"""
def detect_newline(src_bytes):
    if b"\r\n" in src_bytes[:4096]:
        return "\r\n"
    return "\n"
def inject(in_path, out_path):
    with open(in_path, "rb") as f:
        raw = f.read()
    nl = detect_newline(raw)
    src = raw.decode("latin-1")
    # 1) Inject Salvo globals into endglobals
    eg = "endglobals" + nl
    if eg not in src:
        raise SystemExit("ERROR: no 'endglobals' found")
    extra_g = SALVO_GLOBALS.replace("\n", nl) + nl
    idx = src.find(eg)
    src = src[:idx] + extra_g + src[idx:]
    print("[SALVO] inserted globals")
    # 2) Inject Salvo functions after endglobals
    idx_after = src.find(eg) + len(eg)
    funcs = SALVO_FUNCTIONS_TEMPLATE.replace(
        "__IS_RANGED_TROOP_PLACEHOLDER__", build_is_ranged_troop()
    )
    funcs = funcs.replace("__PRIORITY_PICK_FUNCTIONS__", build_priority_pick_functions())
    funcs = funcs.replace("__TICK_SALVO__", f"{TICK_SALVO:.2f}")
    funcs = funcs.replace("\n", nl)
    src = src[:idx_after] + funcs + src[idx_after:]
    print("[SALVO] inserted functions")
    # 3) Hook SalvoInit into main()
    main_pat = re.compile(
        r'function main takes nothing returns nothing' + re.escape(nl)
        + r'(.*?)' + re.escape(nl) + r'endfunction',
        re.DOTALL,
    )
    m_main = main_pat.search(src)
    if m_main and "call Trig_AIML_SalvoInit()" not in src:
        body = m_main.group(1)
        new_main = (
            f"function main takes nothing returns nothing{nl}"
            f"{body}{nl}"
            f"    call Trig_AIML_SalvoInit(){nl}"
            f"endfunction"
        )
        src = src[: m_main.start()] + new_main + src[m_main.end():]
        print("[SALVO] hooked SalvoInit into main()")
    # 4) Write out
    with open(out_path, "wb") as f:
        f.write(src.encode("latin-1"))
    print(f"[SALVO] OK -> {out_path} ({len(src)} bytes)")
if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(64)
    inject(sys.argv[1], sys.argv[2])
