"""Короткий подбор пресета по кадрам фоновой сцены главного меню."""

from hashlib import sha256

from src.preferences import Quality


class Calibration:
    def __init__(self, hardware, graphics, size, cap):
        width, height = size
        signature = (
            hardware.processor, hardware.available_processors, hardware.memory_bytes,
            graphics.renderer, graphics.vendor, graphics.version, size, cap,
        )
        self.key = sha256(repr(signature).encode("utf-8")).hexdigest()[:20]
        processors = hardware.available_processors or 1
        enough_memory = hardware.memory_bytes is None or hardware.memory_bytes >= 6 * 2**30
        if processors < 4 or "depth textures" not in graphics.features or not enough_memory:
            self.options = (Quality.LOW,)
        elif (width * height <= 1920 * 1080 and "MSAA" in graphics.features
              and (graphics.dedicated_bytes or 0) >= 3 * 2**30):
            self.options = (Quality.HIGH, Quality.MEDIUM, Quality.LOW)
        else:
            self.options = (Quality.MEDIUM, Quality.LOW)
        self.index = 0
        self.target = 1 / min(60, cap or 60)
        self.restart_stage()

    @property
    def candidate(self):
        return self.options[self.index]

    def restart_stage(self):
        self.warmup = 10
        self.samples = []

    def sample(self, dt):
        if self.warmup:
            self.warmup -= 1
            return None
        if dt <= 0:
            return None
        self.samples.append(dt)
        if len(self.samples) < 24 and sum(self.samples) < 1.0:
            return None
        ordered = sorted(self.samples)
        p75 = ordered[3 * (len(ordered) - 1) // 4]
        if p75 <= self.target * 1.08 or self.index == len(self.options) - 1:
            return self.candidate
        self.index += 1
        self.restart_stage()
        return None
