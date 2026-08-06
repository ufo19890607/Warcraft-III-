# -*- coding: utf-8 -*-
"""
Unified attack-priority configuration shared by:
- Blademaster HUNT target selection
- Salvo target selection (when BM is absent)

Rules are evaluated in list order. You can reorder, add, or remove rules.

Supported rule types:
1) hero_low_hp
   - hp_threshold: attack hero when current HP is lower than this value
   - range_sq: squared distance check

2) unit
   - id: 4-char Warcraft unit rawcode
   - range_sq: squared distance check
"""

ATTACK_PRIORITY = [
    {
        "type": "hero_low_hp",
        "name": "Low HP Hero",
        "hp_threshold": 300.0,
        "range_sq": 4000000.0,
    },
    {
        "type": "unit",
        "id": "ubsp",
        "name": "Destroyer",
        "range_sq": 640000.0,
    },
    {
        "type": "unit",
        "id": "uobs",
        "name": "Obsidian Statue",
        "range_sq": 640000.0,
    },
    {
        "type": "unit",
        "id": "uban",
        "name": "Banshee",
        "range_sq": 640000.0,
    },
    {
        "type": "unit",
        "id": "ucry",
        "name": "Crypt Fiend",
        "range_sq": 640000.0,
    },
    {
        "type": "unit",
        "id": "ugho",
        "name": "Ghoul",
        "range_sq": 640000.0,
    },
]

SAME_PRIORITY_STATUS_POLICY = {
    # Probe candidates for ensnare-style states (debug run).
    # Keep multiple suspected rawcodes so one match can reveal the actual buff id.
    "ensnared_buffs": ["Bens", "Bena", "Beng", "Benr", "Bent", "Aens", "Aena"],
    "slowed_buffs": ["Bslo", "Bfro"],
    "purged_buffs": ["Bprg"],
    "ensnared_max_distance": 800.0,
}


def _normalize_unit_id(raw_id):
    if not isinstance(raw_id, str):
        return None
    unit_id = raw_id.strip().strip("'").strip('"')
    if len(unit_id) != 4:
        return None
    return unit_id


def get_attack_priority_rules():
    """Return validated priority rules in execution order."""
    rules = []
    for raw in ATTACK_PRIORITY:
        if not isinstance(raw, dict):
            continue
        rule_type = str(raw.get("type", "")).strip().lower()
        if rule_type == "hero_low_hp":
            try:
                hp_threshold = float(raw.get("hp_threshold", 300.0))
                range_sq = float(raw.get("range_sq", 4000000.0))
            except Exception:
                continue
            rules.append(
                {
                    "type": "hero_low_hp",
                    "name": str(raw.get("name", "Low HP Hero")),
                    "hp_threshold": hp_threshold,
                    "range_sq": range_sq,
                }
            )
        elif rule_type == "unit":
            unit_id = _normalize_unit_id(raw.get("id"))
            if unit_id is None:
                continue
            try:
                range_sq = float(raw.get("range_sq", 640000.0))
            except Exception:
                range_sq = 640000.0
            rules.append(
                {
                    "type": "unit",
                    "id": unit_id,
                    "name": str(raw.get("name", unit_id)),
                    "range_sq": range_sq,
                }
            )
    return rules


def get_target_id_list():
    """Backward-compatible helper: return ordered unit IDs only."""
    return [r["id"] for r in get_attack_priority_rules() if r.get("type") == "unit"]


def get_target_name(key):
    """Resolve human-readable name by unit id or special hero key."""
    for rule in get_attack_priority_rules():
        if rule.get("type") == "hero_low_hp" and key == "hero_low_hp":
            return rule.get("name", "Low HP Hero")
        if rule.get("type") == "unit" and rule.get("id") == key:
            return rule.get("name", key)
    return key



def _normalize_buff_id(raw_id):
    if not isinstance(raw_id, str):
        return None
    buff_id = raw_id.strip().strip("'").strip('"')
    if len(buff_id) != 4:
        return None
    return buff_id


def get_same_priority_status_policy():
    """Return validated same-priority status preference policy."""
    raw = SAME_PRIORITY_STATUS_POLICY
    if not isinstance(raw, dict):
        raise RuntimeError('SAME_PRIORITY_STATUS_POLICY must be dict')

    def _load_buff_list(key):
        vals = raw.get(key)
        if not isinstance(vals, list) or len(vals) == 0:
            raise RuntimeError(f'{key} must be a non-empty list')
        out = []
        for idx, val in enumerate(vals, start=1):
            bid = _normalize_buff_id(val)
            if bid is None:
                raise RuntimeError(f'invalid buff rawcode in {key}[{idx}]')
            out.append(bid)
        return out

    ensnared_max_distance = float(raw.get('ensnared_max_distance', 800.0))
    if ensnared_max_distance <= 0:
        raise RuntimeError('ensnared_max_distance must be > 0')

    return {
        'ensnared_buffs': _load_buff_list('ensnared_buffs'),
        'slowed_buffs': _load_buff_list('slowed_buffs'),
        'purged_buffs': _load_buff_list('purged_buffs'),
        'ensnared_max_distance': ensnared_max_distance,
        'ensnared_max_distance_sq': ensnared_max_distance * ensnared_max_distance,
    }
