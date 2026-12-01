"""Read the game's upper-left HP bar without reading account or chat text."""
import numpy as np


def health_empty(image, realm):
    if realm not in ('cn', 'intl') or image is None:
        return None
    frame = np.asarray(image.convert('RGB'))
    height, width = frame.shape[:2]
    if width < 400 or height < 250:
        return None

    def region(left, top, right, bottom):
        return frame[round(height * top):round(height * bottom),
                     round(width * left):round(width * right)]

    left = .106 if realm == 'cn' else .095
    hp = region(left, .049, .179, .059)
    mp = region(left, .071, .179, .081)
    fp = region(left, .092, .179, .102)
    if min(hp.size, mp.size, fp.size) == 0:
        return None
    red = (hp[:, :, 0] > 90) & (hp[:, :, 0] > hp[:, :, 1] * 1.35) & (hp[:, :, 0] > hp[:, :, 2] * 1.2)
    blue = (mp[:, :, 2] > 90) & (mp[:, :, 2] > mp[:, :, 0] * 1.25) & (mp[:, :, 2] > mp[:, :, 1] * 1.05)
    green = (fp[:, :, 1] > 85) & (fp[:, :, 1] > fp[:, :, 0] * 1.25) & (fp[:, :, 1] > fp[:, :, 2] * 1.10)
    if max(float(blue.mean()), float(green.mean())) < .20:
        return None
    return float(red.mean()) < .05


class EmptyHealth:
    def __init__(self, threshold_seconds=300, confirmations=3):
        self.threshold_seconds = threshold_seconds
        self.confirmations = confirmations
        self.since = None
        self.count = 0
        self.alerted = False
        self.close_due = False

    def observe(self, empty, now):
        if empty is not True:
            recovered = self.alerted
            self.since = None
            self.count = 0
            self.alerted = False
            self.close_due = False
            return ['recovered'] if recovered else []
        if self.since is None:
            self.since = now
        self.count += 1
        events = []
        if self.count >= self.confirmations and not self.alerted:
            self.alerted = True
            events.append('alert')
        if self.alerted and not self.close_due and now - self.since >= self.threshold_seconds:
            self.close_due = True
            events.append('close')
        return events
