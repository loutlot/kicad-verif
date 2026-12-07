"""Regression tests. No KiCad needed: kicad-cli is replaced by a failing stub where relevant."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import audit_pcb  # noqa: E402
import ci_verify  # noqa: E402


def board(zone_fill_layer="F.Cu", via_x=20.0, pad_x=0.0):
    return f'''(kicad_pcb
 (layers (0 "F.Cu" signal) (2 "B.Cu" signal))
 (footprint "lib:R" (layer "F.Cu") (at 10 10) (property "Reference" "R1")
  (pad "1" smd rect (at {pad_x} 0) (size 1 1) (layers "F.Cu") (net "GND")))
 (via (at {via_x} 10) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") (net "GND"))
 (zone (net "GND") (layers "F.Cu") (fill yes) (filled_polygon (layer "{zone_fill_layer}") (pts)))
)'''


class PcbTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "b.kicad_pcb"
            path.write_text(text)
            return audit_pcb.load_board(path)

    def ids(self, text, profile=None):
        found = audit_pcb.routing_checks(self.load(text), {"ground_nets": ["GND"], **(profile or {})})
        return {f["id"]: f["severity"] for f in found}

    def test_truncated_file_is_rejected(self):
        with self.assertRaises(ValueError):
            self.load(board()[:-3])

    def test_pour_is_judged_by_filled_layer(self):
        ids = self.ids(board(zone_fill_layer="B.Cu"))
        self.assertIn("pour_missing:F.Cu", ids)
        self.assertNotIn("pour_missing:B.Cu", ids)

    def test_via_in_pad_follows_process_policy(self):
        self.assertEqual(self.ids(board(via_x=10))["via_in_pad:R1.1"], "FAIL")
        self.assertNotIn("via_in_pad:R1.1", self.ids(board(via_x=10), {"via_in_pad": "allow_filled_capped"}))

    def test_unknown_net_rule_does_not_silently_pass(self):
        self.assertIn("net_rule:NOPE", self.ids(board(), {"net_rules": {"NOPE": {"max_vias": 0}}}))

    def test_pad_geometry_change_is_placement_drift(self):
        self.assertNotEqual(self.load(board())["manifest"], self.load(board(pad_x=0.2))["manifest"])


class LearnedFromReviewsTests(unittest.TestCase):
    def test_loose_board_setup_fails_even_if_drc_would_pass(self):
        project = {"board": {"design_settings": {"rules": {"min_copper_edge_clearance": 0.0, "min_clearance": 0.0}}},
                   "net_settings": {"classes": [{"clearance": 0.2}]}}
        found = ci_verify.fab_rule_findings(project, {"min_copper_edge_clearance": 0.2, "min_clearance": 0.127})
        self.assertEqual([f["id"] for f in found], ["board_setup:min_copper_edge_clearance"])

    def test_sharp_angle_at_three_way_junction(self):
        def seg(end):
            return {"net": "N", "layer": "F.Cu", "start": (0, 0), "end": end, "arc": False, "length": 1}
        self.assertFalse(audit_pcb.sharp_angles([seg((1, 0)), seg((-1, 0))], 95))
        self.assertFalse(audit_pcb.sharp_angles([seg((1, 0)), seg((-1, 0)), seg((0, 1))], 95))  # square tee
        self.assertTrue(audit_pcb.sharp_angles([seg((1, 0)), seg((0, 1))], 95))  # 90 degree bend
        self.assertTrue(audit_pcb.sharp_angles([seg((1, 0)), seg((-1, 0)), seg((1, 1))], 95))

    def test_bend_inside_pad_is_ignored(self):
        def seg(end):
            return {"net": "N", "layer": "F.Cu", "start": (0, 0), "end": end, "arc": False, "length": 1, "width": 0.2}
        pad = {"ref": "R1", "num": "1", "net": "N", "type": "smd", "shape": "rect", "x": 0, "y": 0,
               "w": 1, "h": 1, "angle": 0, "layers": ["F.Cu"]}
        def flagged(pads):
            board = {"copper": ["F.Cu"], "zones": [], "vias": [], "pads": pads, "segments": [seg((1, 0)), seg((0, 1))]}
            return any(f["id"] == "trace_angle:N" for f in audit_pcb.routing_checks(board, {"min_trace_angle_deg": 95}))
        self.assertFalse(flagged([pad]))
        self.assertTrue(flagged([{**pad, "x": 5}]))

    def test_narrow_exception_is_bounded_and_needs_reason(self):
        board = {"copper": ["F.Cu"], "zones": [], "vias": [], "pads": [{"ref": "J1", "num": "1", "net": "P", "type": "thru_hole"}],
                 "segments": [{"net": "P", "layer": "B.Cu", "width": 0.25, "length": 10}]}
        def failed(**ex):
            rule = {"min_width_mm": 0.8, "narrow_exceptions": [
                {"min_width_mm": 0.25, "layers": ["B.Cu"], "max_total_length_mm": 11, "reason": "sense", **ex}]}
            return any(f["id"] == "net_width:P" for f in audit_pcb.routing_checks(board, {"net_rules": {"P": rule}}))
        self.assertFalse(failed())
        self.assertTrue(failed(max_total_length_mm=5))
        self.assertTrue(failed(layers=["F.Cu"]))
        self.assertTrue(failed(reason=""))

    def test_pad_gap_is_edge_to_edge_and_checks_nets(self):
        def pad(ref, x, net="N", w=2.0):
            return {"ref": ref, "num": "1", "net": net, "shape": "rect", "x": x, "y": 0, "w": w, "h": 0.5, "angle": 0}
        self.assertAlmostEqual(audit_pcb.pad_gap(pad("A", 0), pad("B", 3)), 1.0)
        rule = {"pad_distance_rules": [{"from": "A.1", "to": "B.1", "max_mm": 2}]}
        self.assertFalse(audit_pcb.placement_checks({"pads": [pad("A", 0), pad("B", 3)]}, rule))
        self.assertTrue(audit_pcb.placement_checks({"pads": [pad("A", 0), pad("B", 3, "M")]}, rule))

    def test_stale_cpl_row_is_caught(self):
        fps = {"C10": {"x": 51.6, "y": 95.3, "rot": 270.0, "side": "F.Cu", "attr": ["smd"]}}
        def ids(x, y, rot):
            row = {"Designator": "C10", "Mid X": x, "Mid Y": y, "Layer": "Top", "Rotation": rot}
            return [f["id"] for f in ci_verify.cpl_findings([row], fps, {"cpl_origin": [50, 116]})]
        self.assertEqual(ids("1.600mm", "20.700mm", "270"), [])
        self.assertEqual(ids("3.200mm", "24.500mm", "0.0"), ["cpl:position:C10", "cpl:rotation:C10"])
        self.assertEqual([f["id"] for f in ci_verify.cpl_findings([], fps, {"cpl_origin": [50, 116]})], ["cpl:missing:C10"])


class GateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        profile = {"requirements": "requirements.md", "ground_nets": ["GND"],
                   "risks": {k: {"applies": False, "note": "n/a"} for k in ci_verify.RISKS},
                   "fab_minimums": {k: 0.1 for k in ci_verify.REQUIRED_FAB_RULES},
                   "fab_process": "2-layer",
                   "project": "b.kicad_pro", "schematic": "b.kicad_sch", "bom": "bom.csv"}
        (self.root / "kicad-verif.json").write_text(json.dumps(profile))
        (self.root / "requirements.md").write_text("limits")

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, script, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPTS / script), *args, "--dir", str(self.root)],
                              capture_output=True, text=True, env={**os.environ, **(env or {})})

    def ci(self, stage, env=None):
        res = self.run_script("ci_verify.py", "--stage", str(stage), env=env)
        report = json.loads((self.root / f".kicad-verif/ci_stage_{stage}.json").read_text())
        return res.returncode, report

    def lock(self, text):
        (self.root / "audit.md").write_text(text)
        return self.run_script("gate_check.py", "lock", "--stage", "0", "--auditor", "peer",
                               "--audit", "audit.md").returncode

    def test_lock_needs_ci_and_bound_verdict(self):
        self.assertEqual(self.lock("VERDICT: GO\n"), 1)  # no CI run
        code, report = self.ci(0)
        self.assertEqual(code, 0, report)
        self.assertEqual(self.lock("VERDICT: GO\n"), 1)  # not bound to inputs
        good = f"INPUTS: {report['inputs_digest']}\nVERDICT: GO\n"
        self.assertEqual(self.lock(good), 0)
        self.ci(0)  # re-running CI keeps the gate valid
        self.assertEqual(self.run_script("gate_check.py", "verify", "--stage", "0").returncode, 0)
        (self.root / "requirements.md").write_text("changed")
        self.assertEqual(self.run_script("gate_check.py", "verify", "--stage", "0").returncode, 1)
        self.assertIn("modified", self.run_script("gate_check.py", "status").stdout)

    def test_review_report_cannot_lock(self):
        res = self.run_script("ci_verify.py", "--stage", "0", "--review")
        self.assertEqual(res.returncode, 0, res.stdout)
        report = json.loads((self.root / ".kicad-verif/review_stage_0.json").read_text())
        self.assertEqual(self.lock(f"INPUTS: {report['inputs_digest']}\nVERDICT: GO\n"), 1)

    def test_stage_without_previous_gate_fails(self):
        self.assertEqual(self.ci(1)[0], 1)

    def test_tool_error_fails_closed(self):
        _, report = self.ci(0)
        self.lock(f"INPUTS: {report['inputs_digest']}\nVERDICT: GO\n")
        (self.root / "b.kicad_pro").write_text("{}")
        (self.root / "b.kicad_sch").write_text("(kicad_sch)")
        stub = self.root / "stub"
        stub.write_text("#!/bin/sh\nexit 9\n")
        stub.chmod(0o755)
        code, report = self.ci(1, env={"KICAD_CLI": str(stub)})
        self.assertEqual((code, report["status"]), (1, "FAIL"))
        self.assertIn("exited 9", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
