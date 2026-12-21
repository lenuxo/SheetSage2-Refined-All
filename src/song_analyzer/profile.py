"""Optional stage measurements. RSS samples include resident file-backed pages."""

import time
from contextlib import contextmanager
from threading import Event, Thread

import psutil
import torch


class Profile:
    def __init__(self, enabled=False, device="cpu"):
        self.enabled = enabled
        self.device = device
        self.stages = {}
        self.process = psutil.Process() if enabled else None

    def rss(self):
        return round(self.process.memory_info().rss / 2**20, 2)

    @contextmanager
    def stage(self, name):
        if not self.enabled:
            yield
            return
        start = time.perf_counter()

        def driver():
            return round(torch.mps.driver_allocated_memory() / 2**20, 2)

        gpu_peak = driver() if self.device == "mps" else 0
        stop = Event()
        peak = self.rss()

        def sample():
            nonlocal peak, gpu_peak
            while not stop.wait(0.05):
                peak = max(peak, self.rss())
                if self.device == "mps":
                    gpu_peak = max(gpu_peak, driver())

        thread = Thread(target=sample, daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join()
            end = self.rss()
            stats = self.stages.setdefault(
                name, dict(seconds=0, peak_rss_mib=0, calls=0)
            )
            stats["calls"] += 1
            stats["seconds"] = round(stats["seconds"] + time.perf_counter() - start, 4)
            stats["peak_rss_mib"] = max(stats["peak_rss_mib"], peak, end)
            stats["end_rss_mib"] = end
            if self.device == "mps":
                stats["end_mps_driver_mib"] = driver()
                stats["peak_mps_driver_mib"] = max(
                    stats.get("peak_mps_driver_mib", 0),
                    gpu_peak,
                    stats["end_mps_driver_mib"],
                )

    def run(self, name, function, *args, **kwargs):
        with self.stage(name):
            return function(*args, **kwargs)
