import unittest

import torch
from torch import nn

from song_analyzer.profile import Profile
from tsumugi_chords.axis import _stem_conv


class MemoryTests(unittest.TestCase):
    @torch.no_grad()
    def test_tiled_conv_matches_full_at_edges_and_seams(self):
        for kernel in (5, 7):
            conv = nn.Conv2d(3, 4, kernel, padding=kernel // 2)
            for length in (95, 96, 97, 192, 193, 299):
                with self.subTest(kernel=kernel, length=length):
                    x = torch.randn(2, 3, length, 23)
                    torch.testing.assert_close(_stem_conv(conv, x), conv(x))

    def test_optional_profile(self):
        profile = Profile()
        self.assertEqual(profile.run("test", sum, [1, 2]), 3)
        self.assertEqual(profile.stages, {})
        profile = Profile(True)
        with profile.stage("song"):
            for _ in range(2):
                profile.run("encoder", sum, [1, 2])
        self.assertEqual(profile.stages["encoder"]["calls"], 2)
        stats = profile.stages["song"]
        self.assertGreaterEqual(stats["peak_rss_mib"], stats["end_rss_mib"])
        self.assertGreater(stats["seconds"], 0)
