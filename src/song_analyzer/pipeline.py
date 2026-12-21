import json
import time
from collections import Counter
from dataclasses import asdict
from statistics import median

import soundfile as sf
import torch
from sheetsage2_refined.keys import HeadKeys
from sheetsage2_refined.melody import HeadMelody
from sheetsage2_refined.sections import HeadSections, load_sections
from tsumugi_chords import HeadChords
from tsumugi_genres import HeadGenres

from torchaudio.functional import resample
from tsumugi_chords.axis import RATE
from tsumugi_genres.genres import per_second
from .profile import Profile
from .models import SHEET, GENRES, CHORDS, REVISIONS, ensure
from .tasks import TASKS as TASKS, expand as expand


def summarize(data):
    beats = data["beats"]
    gaps = [b - a for a, b in zip(beats, beats[1:]) if b > a]
    keys = Counter()
    meters = Counter()
    for key in data["keys"]:
        keys[key["key"]] += key["end"] - key["start"]
    changes, tempos = [], []
    bars = data["bars"]
    for i, bar in enumerate(bars):
        meter = bar.get("meter")
        if meter:
            meters[meter] += 1
            if not changes or changes[-1]["meter"] != meter:
                changes.append({"start": bar["start"], "meter": meter})
        if i + 1 < len(bars):
            duration = bars[i + 1]["start"] - bar["start"]
            if duration > 0 and bar["beats"]:
                tempos.append(
                    {
                        "start": bar["start"],
                        "bpm": round(60 * bar["beats"] / duration, 2),
                    }
                )
    data.update(
        time_signatures=changes,
        tempo_changes=tempos,
        summary={
            "bpm": round(60 / median(gaps), 2) if gaps else None,
            "key": max(keys, key=keys.get, default=None),
            "time_signature": max(meters, key=meters.get, default=None),
        },
    )


def bound_times(data, duration):
    def bound(t):
        return max(0.0, min(duration, t))

    for key in ("beats", "downbeats"):
        data[key] = [bound(t) for t in data[key]]
    for key in ("bars", "keys", "melody", "sections", "chords"):
        for event in data[key]:
            for field in ("start", "end"):
                if field in event:
                    event[field] = bound(event[field])


class EncoderRunner(torch.nn.Module):
    """Track window calls and isolate MPS acceleration from CPU-only postprocessing."""

    def __init__(self, encoder, device):
        super().__init__()
        self.encoder = encoder.to(device)
        if device == "mps":
            # CPU STFT avoids the MPS complex-output resize warning.
            self.encoder.frontend.cpu()
        self.config = encoder.config
        self.device = device
        self.calls = 0
        self.profile = Profile()

    def forward(self, wave):
        self.calls += 1
        return self.profile.run("encoder", self._encode, wave)

    def _encode(self, wave):
        if self.device == "mps":
            states = [
                x.cpu() for x in self.encoder.forward_mel(self.encoder.frontend(wave))
            ]
            torch.mps.empty_cache()
            return states
        return self.encoder(wave)


class MPSStem(torch.nn.Module):
    """Accelerate the chord CNN while keeping the complex CQT and decoder on CPU."""

    def __init__(self, stem):
        super().__init__()
        self.stem = stem.to("mps")

    def forward(self, x):
        return self.stem(x.to("mps")).cpu()


class Analyzer:
    def __init__(
        self,
        tasks,
        device="cpu",
        engine="baseline",
        offline=False,
        profile=False,
        models_dir=None,
    ):
        self.models_dir = models_dir
        self.profile = Profile(profile, device)
        self.profile.run("load", self._load, tasks, device, engine, offline)
        self.load_stats = self.profile.stages.copy()

    def _load(self, tasks, device, engine, offline):
        self.tasks, self.device, self.engine = expand(tasks), device, engine
        repos = [SHEET] + [
            r for t, r in (("genres", GENRES), ("chords", CHORDS)) if t in tasks
        ]
        self.models = {repo: REVISIONS[repo] for repo in repos}
        paths = {repo: ensure(repo, offline, self.models_dir) for repo in repos}
        root = paths[SHEET]
        cfg = json.loads((root / "config.json").read_text())
        if device == "mps":
            device = "cpu"
        self.head_device = device
        self.keys = HeadKeys.load(root, device=device)
        heads = self.keys.heads
        self.beats = heads.beats
        self.beats.encoder = EncoderRunner(self.beats.encoder, self.device)
        if "sections" in tasks:
            c = cfg["section_tracker"]
            net, priors = load_sections(root / c["head"], torch.device(device))
            self.sections = HeadSections(
                self.beats,
                heads.melody,
                net,
                priors,
                torch.device(device),
                **c["decoding"],
            )
        if "melody" in tasks:
            self.melody = HeadMelody(
                self.beats.encoder,
                heads.melody,
                torch.device(device),
                True,
                **cfg["melody_tracker"]["decoding"],
            )
        if "genres" in tasks:
            self.genres = HeadGenres.load(
                paths[GENRES], device, encoder=self.beats.encoder
            )
        if "chords" in tasks:
            self.chords = HeadChords.load(paths[CHORDS], device)
            if self.device == "mps":
                notes = self.chords.model.notes
                notes.stem = MPSStem(notes.stem)

    def baseline(self, path):
        out = {}
        if "keys" in self.tasks:
            out.update(self.profile.run("keys", self.keys.transcribe, path))
        if "sections" in self.tasks:
            out.update(self.profile.run("sections", self.sections.transcribe, path))
        if "beats" in self.tasks and "beats" not in out:
            out.update(self.profile.run("beats", self.beats.track, path))
        if "melody" in self.tasks:
            out["melody"] = self.profile.run("melody", self.melody.transcribe, path)[
                "notes"
            ]
        if "genres" in self.tasks:
            out["genres"] = self.profile.run("genres", self.genres.predict, path)
        return out

    def shared(self, mono):
        seconds, logits = [], []

        def collect(states, keep, melody):
            if "genres" in self.tasks:
                # Full windows are whole seconds. Only the last one can be partial.
                seconds.append(per_second([(states, keep)], self.genres.layers).cpu())
            if "melody" in self.tasks:
                logits.append({k: v[0].float().cpu() for k, v in melody.items()})

        frames = self.profile.run(
            "frames",
            self.keys.heads.frames,
            mono,
            self.keys.chord if "keys" in self.tasks else None,
            on_window=collect,
        )
        out = {}
        if "keys" in self.tasks:
            out.update(self.profile.run("keys", self.keys.keys, frames))
        if "sections" in self.tasks:
            out.update(self.profile.run("sections", self.sections.sections, frames))
        if "beats" in self.tasks and "beats" not in out:
            out.update(
                self.profile.run(
                    "beats", self.beats.track_probabilities, frames["probs"]
                )
            )
        if logits:
            merged = {k: torch.cat([x[k] for x in logits]) for k in logits[0]}
            out["melody"] = self.profile.run(
                "melody", self.melody.notes, self.melody.from_logits(merged)
            )
        if seconds:
            scores = self.profile.run(
                "genres", self.genres.scores_from_seconds, torch.cat(seconds, 1)
            )
            out["genres"] = self.genres.rank(scores)
        return out

    @torch.no_grad()
    def analyze(self, path, original):
        self.profile.stages = {}
        self.beats.encoder.profile = self.profile
        try:
            result = self.profile.run("song", self._analyze, path, original)
        finally:
            if self.device == "mps":
                torch.mps.empty_cache()
        if self.profile.enabled:
            result["metadata"]["profile"] = self.load_stats | self.profile.stages
        return result

    def _analyze(self, path, original):
        start = time.perf_counter()
        duration = sf.info(path).duration
        if duration <= 0:
            raise ValueError("Audio is empty.")
        self.beats.encoder.calls = 0
        stereo = None
        if self.engine == "shared" and len(self.tasks) > 1:
            with self.profile.stage("audio"):
                audio, rate = sf.read(path, dtype="float32", always_2d=True)
                wave = torch.from_numpy(audio.T)
                mono = resample(
                    wave.mean(0), rate, self.beats.encoder.config.sample_rate
                )
                if "chords" in self.tasks:
                    channels = wave[:2] if len(wave) >= 2 else wave.expand(2, -1)
                    stereo = resample(channels, rate, RATE)
                    del channels
                del wave, audio
            out = self.shared(mono)
            del mono
        else:
            out = self.baseline(path)
        if "chords" in self.tasks:
            info = {k: out[k] for k in ("beats", "downbeats", "keys")}
            info["duration"] = duration
            out["chords"] = [
                asdict(c)
                for c in self.profile.run(
                    "chords", self.chords.transcribe, path, info, stereo=stereo
                )["chords"]
            ]
        data = {k: out.get(k, []) for k in sorted(TASKS | {"bars", "downbeats"})}
        bound_times(data, duration)
        summarize(data)
        return dict(
            schema_version="1.0",
            audio=dict(
                filename=original.name, path=str(original.resolve()), duration=duration
            ),
            **data,
            metadata=dict(
                tasks=sorted(self.tasks),
                device=self.device,
                head_device=self.head_device,
                chord_stem_device=self.device if "chords" in self.tasks else None,
                encoder_calls=self.beats.encoder.calls,
                engine=self.engine,
                models=self.models,
                seconds=round(time.perf_counter() - start, 3),
            ),
        )
