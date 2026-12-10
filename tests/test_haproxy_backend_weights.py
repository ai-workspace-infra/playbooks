import json
import subprocess
import sys
import unittest
from pathlib import Path


RENDER = Path(__file__).resolve().parents[1] / "roles/vhosts/haproxy/files/render-weights.py"
BEFORE = "backend be_xray_xhttp\n    mode http\n"
AFTER = "\nbackend be_xconnect_gateway\n    server gw /run/gateway.sock proto h2 weight 5\n"


class HAProxyBackendWeightsTest(unittest.TestCase):
    def render(self, config, weights):
        return subprocess.run(
            [sys.executable, str(RENDER), json.dumps(weights)],
            input=config, text=True, capture_output=True, check=False,
        )

    def test_adds_explicit_weight_to_existing_single_backend(self):
        config = BEFORE + "    server xray /dev/shm/xray.sock proto h2 # local\n" + AFTER
        expected = config.replace("proto h2 # local", "proto h2 weight 100 # local")
        first = self.render(config, {"xray": 100})
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, expected)
        self.assertEqual(self.render(first.stdout, {"xray": 100}).stdout, expected)

    def test_converges_the_existing_dual_backend(self):
        config = (
            BEFORE
            + "    server xray /dev/shm/xray.sock proto h2 weight 70\n"
            + "# remote peer remains available for health checks\n"
            + "    server peer peer.example:443 ssl weight 30 check\n"
            + AFTER
        )
        result = self.render(config, {"xray": 100, "peer": 0})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, config.replace("weight 70", "weight 100").replace("weight 30", "weight 0"))
        self.assertNotEqual(self.render(config, {"xray": 100}).returncode, 0)

    def test_refuses_to_disable_every_backend(self):
        config = BEFORE + "    server xray /dev/shm/xray.sock proto h2\n" + AFTER
        self.assertNotEqual(self.render(config, {"xray": 0}).returncode, 0)
