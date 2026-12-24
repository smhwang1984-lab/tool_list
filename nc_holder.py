# -*- coding: utf-8 -*-
"""v2.9.6: 밀링 홀더 이름 해석과 홀더 치수 저장소(순수 파이썬, Qt 비의존).

NC 주석의 홀더 이름 `BT40-SK16-120`은 테이퍼-척 종류-길이다. 길이(120)는 **기준면(게이지 라인)에서
홀더 끝까지**다(2026-12-24 사용자 확정). 이름에 없는 지름은 척 종류(SK16)마다 한 번 등록해 두고 쓴다.

홀더 모양은 아래(공구 쪽)부터 쌓은 원통이다.
    1단(앞부분·너트) - 2단(몸통) - ... - 맨 위 단 - 플랜지 - 기준면
- 단은 기본 2개이고 1~6개까지 늘리고 줄일 수 있다. 맨 위 단의 길이는 저장하지 않는다
  (기준면 길이에서 나머지를 뺀 값) — 그래서 길이가 다른 홀더(90, 120)에 같은 치수를 쓴다.
- 플랜지는 테이퍼마다 하나다.
- 홀더 끝은 공구 끝에서 돌출 길이(SO)만큼 위에 있다.

안드로이드 앱의 src/core/holderSpec.ts와 같은 규칙이어야 한다.
"""
import json
import math
import os
import re

MIN_STAGES = 1
DEFAULT_STAGES = 2
MAX_STAGES = 6

# 테이퍼 -> (플랜지 지름, 기준면에서 플랜지 아랫면까지). 규격 값이고 사용자가 고칠 수 있다.
DEFAULT_FLANGES = {
    'BT30': (46.0, 22.0), 'BT40': (63.0, 27.0), 'BT50': (100.0, 38.0),
    'BBT30': (46.0, 22.0), 'BBT40': (63.0, 27.0), 'BBT50': (100.0, 38.0),
    'HSKA63': (63.0, 26.0), 'HSKA100': (100.0, 29.0),
}

_NAME_RE = re.compile(r'^((?:BT|BBT|CAT|SK|DIN|HSK-?[A-F]?)\d+)-(.+)-(\d+(?:\.\d+)?)L?$')


def normalize_holder(name):
    """홀더 이름 비교용 키: 공백 없는 대문자."""
    return re.sub(r'\s+', '', str(name or '')).upper()


def parse_holder_name(name):
    """{'key','taper','chuck','gauge'}. 읽을 수 없는 이름이면 taper·chuck은 '' , gauge는 None."""
    key = normalize_holder(name)
    match = _NAME_RE.match(key)
    if not match or float(match.group(3)) <= 0:
        return {'key': key, 'taper': '', 'chuck': '', 'gauge': None}
    return {'key': key, 'taper': match.group(1).replace('-', ''), 'chuck': match.group(2),
            'gauge': float(match.group(3))}


def _positive(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def clean_stages(raw):
    """[[지름, 길이], ...] → 검사한 목록. 맨 위 단의 길이는 None(자동). 쓸 수 없으면 None."""
    if not isinstance(raw, (list, tuple)) or not MIN_STAGES <= len(raw) <= MAX_STAGES:
        return None
    out = []
    for index, item in enumerate(raw):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            return None
        diameter, length = _positive(item[0]), _positive(item[1])
        top = index == len(raw) - 1
        if diameter is None or (length is None and not top):
            return None
        out.append([diameter, None if top else length])
    return out


def build_holder(stages, gauge, flange=None):
    """홀더 원통 목록 [(반경, 홀더 끝에서 아랫면까지 높이, 윗면 높이)]. 치수가 안 맞으면 ValueError."""
    stages = clean_stages(stages)
    gauge = _positive(gauge)
    if stages is None:
        raise ValueError('단 치수를 모두 넣어야 합니다')
    if gauge is None:
        raise ValueError('기준면에서 홀더 끝까지 길이가 필요합니다')
    flange_height = float(flange[1]) if flange else 0.0
    used = sum(length for _d, length in stages[:-1])
    rest = gauge - flange_height - used
    if rest <= 1e-9:
        raise ValueError('단 길이의 합이 홀더 길이보다 깁니다')
    out = []
    z = 0.0
    for diameter, length in stages:
        height = rest if length is None else length
        out.append((diameter / 2.0, z, z + height))
        z += height
    if flange:
        out.append((float(flange[0]) / 2.0, z, gauge))
    return out


def holder_specs_path(base_dir):
    return os.path.join(str(base_dir), 'holder_specs.json')


class HolderSpecStore:
    """등록한 홀더 치수.

    chuck  : 척 종류(SK16) -> {'stages'}          같은 척을 쓰는 모든 홀더에 쓴다
    holder : 홀더 이름     -> {'stages', 'gauge'}  그 이름에만 쓴다(척 종류보다 먼저 본다)
    flange : 테이퍼(BT40)  -> [지름, 높이]         규격 값을 고친 것만"""

    def __init__(self, path=None):
        self.path = None if path is None else str(path)
        self.chuck, self.holder, self.flange = {}, {}, {}
        self.load()

    def load(self):
        self.replace_with({})
        if not self.path:
            return
        try:
            with open(self.path, 'r', encoding='utf-8') as fp:
                self.replace_with(json.load(fp))
        except (OSError, ValueError, TypeError):
            return

    def replace_with(self, data):
        """JSON 내용으로 통째로 바꾼다. 못 읽는 항목은 버린다. 읽은 항목 수를 돌려준다."""
        self.chuck, self.holder, self.flange = {}, {}, {}
        if not isinstance(data, dict):
            return 0
        for section, target in (('chuck', self.chuck), ('holder', self.holder)):
            entries = data.get(section)
            for key, value in (entries.items() if isinstance(entries, dict) else ()):
                stages = clean_stages(value.get('stages')) if isinstance(value, dict) else None
                key = normalize_holder(key)
                if stages is None or not key:
                    continue
                target[key] = {'stages': stages}
                if section == 'holder' and _positive(value.get('gauge')):
                    target[key]['gauge'] = _positive(value.get('gauge'))
        entries = data.get('flange')
        for key, value in (entries.items() if isinstance(entries, dict) else ()):
            if isinstance(value, (list, tuple)) and len(value) == 2 and all(_positive(v) for v in value):
                self.flange[normalize_holder(key)] = [float(value[0]), float(value[1])]
        return len(self.chuck) + len(self.holder)

    def merge(self, other):
        """다른 저장소의 사양을 더한다(가져오기). 이름이 같으면 가져온 값으로 바꾼다."""
        self.chuck.update(other.chuck)
        self.holder.update(other.holder)
        self.flange.update(other.flange)

    def to_json(self):
        return {'version': 1, 'chuck': self.chuck, 'holder': self.holder, 'flange': self.flange}

    def save(self, path=None):
        target = path or self.path
        if not target:
            return
        os.makedirs(os.path.dirname(target) or '.', exist_ok=True)
        with open(target, 'w', encoding='utf-8') as fp:
            json.dump(self.to_json(), fp, ensure_ascii=False, indent=2, sort_keys=True)

    # -- 찾기 ---------------------------------------------------------------
    def flange_for(self, taper):
        if not taper:
            return None
        value = self.flange.get(taper) or DEFAULT_FLANGES.get(taper)
        return tuple(value) if value else None

    def find(self, name):
        """(어디서 찾았나 'holder'/'chuck'/'', 항목 dict 또는 None)"""
        info = parse_holder_name(name)
        if info['key'] in self.holder:
            return 'holder', self.holder[info['key']]
        if info['chuck'] and info['chuck'] in self.chuck:
            return 'chuck', self.chuck[info['chuck']]
        return '', None

    def resolve(self, name, so):
        """공구 하나의 홀더: {'ok', 'reason', 'solids'}.
        solids = [(반경, 공구 끝에서 아랫면까지, 윗면까지)]. ok가 아니면 reason에 검사하지 못하는 이유."""
        info = parse_holder_name(name)
        if not info['key']:
            return {'ok': False, 'reason': '홀더 이름이 없습니다', 'solids': []}
        _where, entry = self.find(name)
        if entry is None:
            return {'ok': False, 'reason': '홀더 치수가 없습니다', 'solids': []}
        so = _positive(so)
        if so is None:
            return {'ok': False, 'reason': '돌출 길이(SO)가 없습니다', 'solids': []}
        try:
            solids = build_holder(entry['stages'], info['gauge'] or entry.get('gauge'),
                                  self.flange_for(info['taper']))
        except ValueError as exc:
            return {'ok': False, 'reason': str(exc), 'solids': []}
        return {'ok': True, 'reason': '', 'solids': [(r, so + a, so + b) for r, a, b in solids]}

    # -- 바꾸기 -------------------------------------------------------------
    def set_spec(self, section, key, stages, gauge=None):
        """section 'chuck'/'holder'에 저장한다. 치수가 모자라면 ValueError."""
        stages = clean_stages(stages)
        key = normalize_holder(key)
        if stages is None or not key:
            raise ValueError('단 치수를 모두 넣어야 합니다')
        entry = {'stages': stages}
        if section == 'holder':
            if _positive(gauge):
                entry['gauge'] = _positive(gauge)
            self.holder[key] = entry
        else:
            self.chuck[key] = entry

    def remove_spec(self, section, key):
        (self.holder if section == 'holder' else self.chuck).pop(normalize_holder(key), None)

    def set_flange(self, taper, diameter, height):
        if not taper or not _positive(diameter) or not _positive(height):
            return
        value = [float(diameter), float(height)]
        if DEFAULT_FLANGES.get(taper) == tuple(value):
            self.flange.pop(taper, None)
        else:
            self.flange[taper] = value

    def saved_specs(self):
        """저장된 사양 [(section, key, 항목)] — 이름순, 척 종류 먼저."""
        return ([('chuck', key, self.chuck[key]) for key in sorted(self.chuck)]
                + [('holder', key, self.holder[key]) for key in sorted(self.holder)])
