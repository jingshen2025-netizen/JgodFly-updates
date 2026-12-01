"""Detect a large mostly white centered box; this is not CAPTCHA recognition."""
import cv2
import numpy as np
from PIL import Image

ROI = (0.25, 0.25, 0.75, 0.75)
REFERENCE_VIEWPORT = (1180, 760)
REFERENCE_BOX = (369, 148)


def roi_bounds(width, height):
    """Central search area, scaled from the actual game client dimensions."""
    return (round(width * ROI[0]), round(height * ROI[1]),
            round(width * ROI[2]), round(height * ROI[3]))


class LiveTemplate:
    """Reload a replaced local image; use white coverage only for blank samples."""
    def __init__(self, path):
        self.path = path
        self.modified = None
        self.mode = None
        self.template = None

    def reload(self):
        if not self.path.exists():
            changed = self.mode != 'missing' or self.template is not None
            self.mode = 'missing'
            self.template = None
            self.modified = None
            return changed
        modified = self.path.stat().st_mtime_ns
        if modified == self.modified:
            return False
        with Image.open(self.path) as image:
            image.load()
            if image.width < 8 or image.height < 8 or image.width * image.height > 2000000:
                raise ValueError('template dimensions invalid')
            data = np.asarray(image.convert('RGB'))
        gray = cv2.cvtColor(data, cv2.COLOR_RGB2GRAY)
        self.mode = 'dialog' if float(gray.std()) < 12 else 'pattern'
        self.template = gray
        self.modified = modified
        return True

    def find(self, image, realm='intl'):
        if realm == 'cn':
            found = cn_dialog_candidates(image)
            return found[0] if found else None
        if realm == 'intl':
            found = intl_dialog_candidates(image)
            if found:
                return found[0]
        if self.mode == 'missing':
            return None
        if self.mode == 'dialog':
            found = dialog_candidates(image)
            return found[0] if found else None
        frame = cv2.cvtColor(np.asarray(image.convert('RGB')), cv2.COLOR_RGB2GRAY)
        height, width = frame.shape
        x1, y1, x2, y2 = roi_bounds(width, height)
        region = frame[y1:y2, x1:x2]
        best = None
        fitted = min(region.shape[1] / self.template.shape[1],
                     region.shape[0] / self.template.shape[0])
        scales = sorted({.75, 1.0, 1.25, fitted * .75, fitted * .9, fitted})
        for scale in scales:
            template = cv2.resize(self.template, None, fx=scale, fy=scale,
                                  interpolation=cv2.INTER_AREA)
            h,w = template.shape
            if h > region.shape[0] or w > region.shape[1]:
                continue
            scoremap = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
            _,score,_,point = cv2.minMaxLoc(scoremap)
            x,y = x1+point[0],y1+point[1]
            if score >= .75 and (best is None or score > best['score']):
                best={'x':x,'y':y,'width':w,'height':h,'score':round(score,3)}
        return best


def candidates(image, white_fraction=0.30):
    if not 0.1 <= white_fraction <= 0.95:
        raise ValueError('white_fraction must be 0.1..0.95')
    frame = np.asarray(image.convert('RGB'))
    height, width = frame.shape[:2]
    if width < 400 or height < 250:
        return []
    # A CAPTCHA dialog is expected near the game viewport center. Keep tools,
    # HUD and large peripheral white panels out of the search.
    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(frame, cv2.COLOR_RGB2HSV)
    white = ((gray >= 232) & (hsv[:, :, 1] <= 40)).astype(np.uint8)
    integral = cv2.integral(white, sdepth=cv2.CV_32S)
    def count(x1, y1, x2, y2):
        return int(integral[y2, x2] - integral[y1, x2] - integral[y2, x1] + integral[y1, x1])
    search = roi_bounds(width, height)
    matches = []
    for scale in (.9, 1.0, 1.1):
        w = round(width * REFERENCE_BOX[0] / REFERENCE_VIEWPORT[0] * scale)
        h = round(height * REFERENCE_BOX[1] / REFERENCE_VIEWPORT[1] * scale)
        step = max(10, round(min(width, height) * .025 * scale))
        for y in range(search[1], search[3]-h+1, step):
            for x in range(search[0], search[2]-w+1, step):
                if not (width*.40 <= x+w/2 <= width*.60 and
                        height*.42 <= y+h/2 <= height*.58):
                    continue
                fraction = count(x, y, x+w, y+h) / (w*h)
                if fraction < white_fraction:
                    continue
                middle_x, middle_y = x + w//2, y + h//2
                quarters = ((x,y,middle_x,middle_y),
                            (middle_x,y,x+w,middle_y),
                            (x,middle_y,middle_x,y+h),
                            (middle_x,middle_y,x+w,y+h))
                if any(count(*q) / ((q[2]-q[0])*(q[3]-q[1])) < .25
                       for q in quarters):
                    continue
                margin = max(15, round(min(width, height) * .03))
                outer = (max(0,x-margin), max(0,y-margin),
                         min(width,x+w+margin), min(height,y+h+margin))
                outside_area = (outer[2]-outer[0])*(outer[3]-outer[1])-w*h
                outside_white = count(*outer)-count(x,y,x+w,y+h)
                if outside_area < 1 or outside_white/outside_area > .35:
                    continue
                matches.append({'x':x,'y':y,'width':w,'height':h,
                                'white_fraction':round(fraction,3)})
    return sorted(matches, key=lambda m:m['white_fraction'], reverse=True)[:8]


def dialog_candidates(image):
    """Find the centered dark notice above a wide white verification panel."""
    matches = candidates(image, .30)
    if not matches:
        return []
    frame = np.asarray(image.convert('RGB'))
    high = frame.max(axis=2)
    low = frame.min(axis=2)
    neutral_dark = ((high <= 95) & (high - low <= 45)).astype(np.uint8)
    neutral_white = ((low >= 220) & (high - low <= 40)).astype(np.uint8)
    dark_sum = cv2.integral(neutral_dark, sdepth=cv2.CV_32S)
    white_sum = cv2.integral(neutral_white, sdepth=cv2.CV_32S)
    height, width = frame.shape[:2]

    def fraction(table, x1, y1, x2, y2):
        x1, x2 = max(0, x1), min(width, x2)
        y1, y2 = max(0, y1), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            return 0.0
        total = table[y2, x2] - table[y1, x2] - table[y2, x1] + table[y1, x1]
        return float(total) / ((x2 - x1) * (y2 - y1))

    confirmed = []
    for box in matches:
        x, y, w, h = (box[key] for key in ('x', 'y', 'width', 'height'))
        region = lambda left, top, right, bottom: (
            round(x + w * left), round(y + h * top),
            round(x + w * right), round(y + h * bottom))
        dark_top = fraction(dark_sum, *region(.10, .00, .90, .22))
        dark_notice = fraction(dark_sum, *region(.10, -.25, .90, .22))
        white_panel = fraction(white_sum, *region(.08, .35, .92, .90))
        if dark_top < .68 or dark_notice < .58 or white_panel < .60:
            continue
        confirmed.append({**box, 'dialog_score': round(
            (dark_top + dark_notice + white_panel) / 3, 3)})
    return sorted(confirmed, key=lambda box: box['dialog_score'], reverse=True)


def cn_dialog_candidates(image):
    """Find the CN anti-cheat dialog using its dark notice and white slider.

    Coordinates are fractions of the game client. The lower green text is
    deliberately outside every region inspected here.
    """
    frame = np.asarray(image.convert('RGB'))
    height, width = frame.shape[:2]
    if width < 400 or height < 250:
        return []
    high = frame.max(axis=2)
    low = frame.min(axis=2)
    dark = (high <= 90) & (high - low <= 50)
    white = (low >= 215) & (high - low <= 45)

    def coverage(mask, box, relative):
        x, y, w, h = box
        left, top, right, bottom = relative
        x1, y1 = round(x + w * left), round(y + h * top)
        x2, y2 = round(x + w * right), round(y + h * bottom)
        if x1 < 0 or y1 < 0 or x2 > width or y2 > height or x2 <= x1 or y2 <= y1:
            return 0.0
        return float(mask[y1:y2, x1:x2].mean())

    matches = []
    for scale in (.85, 1.0, 1.15):
        w, h = round(width * .310 * scale), round(height * .542 * scale)
        for dx in (-.025, 0, .025):
            for dy in (-.025, 0, .025):
                x = round(width * (.5 + dx) - w / 2)
                y = round(height * (.5 + dy) - h / 2)
                box = (x, y, w, h)
                notice = coverage(dark, box, (.04, .08, .96, .23))
                slider = coverage(white, box, (.28, .31, .96, .40))
                body = coverage(dark, box, (.08, .48, .92, .64))
                if notice < .70 or slider < .72 or body < .75:
                    continue
                matches.append({'x': x, 'y': y, 'width': w, 'height': h,
                                'dialog_score': round((notice + slider + body) / 3, 3)})
    return sorted(matches, key=lambda box: box['dialog_score'], reverse=True)


def intl_dialog_candidates(image):
    """Find the smaller international dialog above its white challenge area.

    All positions are relative to the game client; text below the dialog is
    excluded. This detector is only called for international sessions.
    """
    frame = np.asarray(image.convert('RGB'))
    height, width = frame.shape[:2]
    if width < 400 or height < 250:
        return []
    high = frame.max(axis=2)
    low = frame.min(axis=2)
    dark = (high <= 90) & (high - low <= 50)
    white = (low >= 215) & (high - low <= 45)

    def coverage(mask, box, relative):
        x, y, w, h = box
        left, top, right, bottom = relative
        x1, y1 = round(x + w * left), round(y + h * top)
        x2, y2 = round(x + w * right), round(y + h * bottom)
        if x1 < 0 or y1 < 0 or x2 > width or y2 > height or x2 <= x1 or y2 <= y1:
            return 0.0
        return float(mask[y1:y2, x1:x2].mean())

    matches = []
    for scale in (.85, 1.0, 1.15):
        w, h = round(width * .300 * scale), round(height * .280 * scale)
        for dx in (-.025, 0, .025):
            for dy in (-.025, 0, .025):
                x = round(width * (.5 + dx) - w / 2)
                y = round(height * (.5 + dy) - h / 2)
                box = (x, y, w, h)
                notice = coverage(dark, box, (.04, .14, .96, .44))
                challenge = coverage(white, box, (.08, .55, .92, .87))
                separator = coverage(dark, box, (.08, .47, .92, .52))
                if notice < .70 or challenge < .70 or separator < .70:
                    continue
                matches.append({'x': x, 'y': y, 'width': w, 'height': h,
                                'dialog_score': round((notice + challenge + separator) / 3, 3)})
    return sorted(matches, key=lambda box: box['dialog_score'], reverse=True)


class StableBox:
    def __init__(self, confirmations=3, persistent_seconds=30, gap_seconds=3):
        self.confirmations=confirmations
        self.persistent_seconds=persistent_seconds
        self.gap_seconds=gap_seconds
        self.reset()

    def reset(self):
        self.count=0
        self.first=None
        self.confirmed_at=None
        self.last=None
        self.box=None
        self.confirmed=False
        self.persistent=False

    def observe(self, box, now, valid=True):
        events=[]
        if not valid or (self.last is not None and now-self.last > self.gap_seconds):
            if self.confirmed:events.append('cleared')
            self.reset()
            if not valid:return events
        self.last=now
        if box is None:
            if self.confirmed:events.append('cleared')
            self.reset()
            return events
        if self.box is not None:
            center_distance=abs((box['x']+box['width']/2)-(self.box['x']+self.box['width']/2))+abs((box['y']+box['height']/2)-(self.box['y']+self.box['height']/2))
            if center_distance>35 or abs(box['width']-self.box['width'])>35:
                if self.confirmed:events.append('cleared')
                self.reset()
        if self.first is None:self.first=now
        self.last=now
        self.box=box
        self.count+=1
        if self.count>=self.confirmations and not self.confirmed:
            self.confirmed=True
            self.confirmed_at=now
            events.append('confirmed')
        if self.confirmed and not self.persistent and now-self.confirmed_at>=self.persistent_seconds:
            self.persistent=True
            events.append('persistent')
        return events
