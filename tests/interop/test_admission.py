"""Deterministic token-bucket tests for pre-TLS source admission."""
import json
from pathlib import Path
import unittest
from googly_23.admission import SourceRateLimiter


class SourceAdmission(unittest.TestCase):
    def test_shared_defaults_burst_refill_and_memory(self):
        defaults=json.loads((Path(__file__).resolve().parents[2]/
            'protocol/test-vectors/config-defaults.json').read_text())
        limiter=SourceRateLimiter(defaults['source_connections_per_second'],
            defaults['source_connection_burst'],defaults['max_tracked_sources'])
        self.assertTrue(all(limiter.allow('10.0.0.1',0) for _ in range(128)))
        self.assertFalse(limiter.allow('10.0.0.1',0))
        self.assertTrue(limiter.allow('10.0.0.2',0))
        self.assertTrue(limiter.allow('10.0.0.1',1/64))
        self.assertFalse(limiter.allow('10.0.0.1',1/64))
        for index in range(300):
            limiter.allow(f'10.0.1.{index}',1)
        self.assertEqual(len(limiter.sources),256)
