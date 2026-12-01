"""Prepare the PNGs consumed by the native matcher; never claims OCR validation."""
import hashlib
import json
import os
import re
import threading
from pathlib import Path

import cv2
import numpy as np


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(data, mode='full', text=''):
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None or not (8 <= image.shape[0] <= 240 and 16 <= image.shape[1] <= 1000):
        raise ValueError('请截取一行完整怪物名称，避免整屏或过小截图')
    b, g, r = cv2.split(image.astype(np.int32))
    mask = ((r > 130) & (((r > b * 1.35) & ((g > b * 1.3) | (r > g * 1.5))) |
                        ((r > 195) & (g > 195) & (b > 195)))).astype(np.uint8)
    # Find the text line independently of the screenshot's outer margins.
    rows = np.flatnonzero(mask.sum(axis=1) >= 3)
    if not len(rows):
        raise ValueError('没有找到清晰的名称文字，保留原图')
    bands = np.split(rows, np.flatnonzero(np.diff(rows) > 3) + 1)
    bands = sorted(bands, key=lambda band: int(mask[band[0]:band[-1]+1].sum()), reverse=True)
    band = bands[0]
    if len(bands) > 1 and mask[bands[1][0]:bands[1][-1]+1].sum() > mask[band[0]:band[-1]+1].sum() * .35:
        raise ValueError('截图包含多行文字，请只截取一个怪物名称')
    y0, y1 = int(band[0]), int(band[-1]) + 1
    columns = mask[y0:y1].sum(axis=0)
    xs = np.flatnonzero(columns)
    x0, x1 = int(xs[0]), int(xs[-1]) + 1
    height, width = y1-y0, x1-x0
    density = float(mask[y0:y1, x0:x1].mean())
    if not (7 <= height <= 48 and width >= height * 1.7 and .12 <= density <= .78):
        raise ValueError('名称区域不清晰或背景干扰过多，保留原图')
    right = min(image.shape[1], x1 + 2)
    if mode == 'prefix2':
        if not re.fullmatch(r'[\u3400-\u9fff]{3,20}', text):
            raise ValueError('前两字模式需要填写完整中文怪物名（至少三个字）')
        pitch = width / len(text)
        if not .7 * height <= pitch <= 1.5 * height:
            raise ValueError('填写的名称长度与截图不符，请检查是否截全')
        expected = x0 + pitch * 2
        gaps = [x for x in range(max(x0+1, int(expected-pitch*.25)), min(x1, int(expected+pitch*.25)+1))
                if columns[x] == 0]
        if not gaps:
            raise ValueError('无法可靠分开前两个字，保留原图；请重新截取清晰名称')
        # End in a gap, never include strokes from the third character.
        right = min(gaps, key=lambda x: abs(x-expected)) + 1
    elif mode != 'full':
        raise ValueError('未知的模板模式')
    box = [max(0, x0-2), max(0, y0-2), right, min(image.shape[0], y1+2)]
    crop = image[box[1]:box[3], box[0]:box[2]]
    ok, encoded = cv2.imencode('.png', crop)
    if not ok:
        raise ValueError('无法生成模板')
    return encoded.tobytes(), box


class MonsterTemplateStore:
    def __init__(self, root):
        self.directory = Path(root) / '怪物库'
        self.path = Path(root) / '配置' / 'monster-template-rules.json'
        self.originals = self.path.parent / 'monster-template-originals'
        self.lock = threading.RLock()

    def _read(self):
        if not self.path.exists():
            return {}
        value = json.loads(self.path.read_text(encoding='utf-8'))
        if value.get('version') != 1 or not isinstance(value.get('entries'), dict):
            raise ValueError('模板设置格式错误')
        return value['entries']

    @staticmethod
    def _write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, path)

    def _save(self, entries):
        self._write(self.path, (json.dumps({'version': 1, 'entries': entries}, ensure_ascii=False, indent=2)+'\n').encode())

    def get(self):
        with self.lock:
            return self._read()

    def _pair(self, name):
        if not isinstance(name, str) or not name or len(name) > 120 or any(c in name for c in '/\\:\x00') or name in ('.', '..'):
            raise ValueError('无效的怪物截图名称')
        base = name.removesuffix('·红')
        names = [n for n in (base, base+'·红') if (self.directory/(n+'.png')).is_file()]
        if not names:
            raise ValueError('怪物截图不存在')
        return names

    def _source(self, name, entry):
        data = (self.directory/(name+'.png')).read_bytes()
        if digest(data) == entry.get('outputHash'):
            source_hash = entry.get('sourceHash', '')
            if not re.fullmatch('[a-f0-9]{64}', source_hash):
                raise ValueError('原图记录损坏')
            data = (self.originals/(source_hash+'.png')).read_bytes()
            if digest(data) != source_hash:
                raise ValueError('原图备份校验失败')
        return data

    def apply(self, name, mode, text=''):
        if mode not in ('full', 'prefix2', 'original') or not isinstance(text, str) or len(text) > 80:
            raise ValueError('模板设置无效')
        with self.lock:
            entries = self._read()
            staged = []
            for key in self._pair(name):
                source = self._source(key, entries.get(key, {}))
                output, box = (source, None) if mode == 'original' else prepare(source, mode, text.strip())
                staged.append((key, source, output, box))
            # All paired images must validate before changing either one.
            self.originals.mkdir(parents=True, exist_ok=True)
            for key, source, output, box in staged:
                source_hash = digest(source)
                backup = self.originals/(source_hash+'.png')
                if not backup.exists():
                    backup.write_bytes(source)
                entry = {'mode': mode, 'text': text.strip(), 'sourceHash': source_hash,
                         'outputHash': digest(output), 'box': box}
                # Persist the recovery record before replacing the native template.
                entries[key] = entry
                self._save(entries)
                self._write(self.directory/(key+'.png'), output)
            return {key: entries[key] for key, *_ in staged}

    def sync(self, normalize_new=False):
        with self.lock:
            entries = self._read()
            names = {p.stem.removesuffix('·红') for p in self.directory.glob('*.png')}
            changed, errors = [], []
            for name in sorted(names):
                pair = self._pair(name)
                rule = entries.get(name) or entries.get(name+'·红')
                if rule is None and not normalize_new:
                    continue
                if rule is None:
                    rule = {'mode': 'full', 'text': ''}
                if all(key in entries and digest((self.directory/(key+'.png')).read_bytes()) == entries[key].get('outputHash') for key in pair):
                    continue
                try:
                    self.apply(name, rule['mode'], rule.get('text', ''))
                    changed.append(name)
                except (ValueError, OSError) as exc:
                    errors.append({'name': name, 'error': str(exc)})
            return {'changed': changed, 'errors': errors}
