"""守卫 ADR-091：追距通道 chase 的两个常量提升为可配键（默认零回归）。

钉住三件事：
  1. env 侧读取两个新键，默认值逐位等于原类常量（LEAN_CHASE_DELTA_MPS / DEADBAND_M）；
  2. 使用点读的是实例属性而非硬编码类常量（否则就是 ADR-077 式死配置）；
  3. 配置守卫 check_env_cfg_effectiveness 不把它们报成死配置。
"""
from __future__ import annotations

import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENV = ROOT / "src" / "environments" / "train_fleet_env.py"


def test_chase_keys_read_with_zero_regression_defaults():
    src = ENV.read_text(encoding="utf-8")
    assert "config.get('lean_chase_delta_mps', self.LEAN_CHASE_DELTA_MPS)" in src
    assert "config.get('lean_chase_deadband_m', self.LEAN_CHASE_DEADBAND_M)" in src


def test_chase_use_site_reads_instance_attrs_not_class_constants():
    """使用点必须读实例属性；出现 LEAN_CHASE_* 类常量的地方只能是默认值与类定义。"""
    src = ENV.read_text(encoding="utf-8")
    use = "if gap_err > self.lean_chase_deadband_m:"
    assert use in src, "使用点未改成实例属性"
    i = src.index(use)
    block = src[i:i + 220]
    assert "lead_speed + self.lean_chase_delta_mps" in block
    assert "self.LEAN_CHASE_DELTA_MPS" not in block
    assert "self.LEAN_CHASE_DEADBAND_M" not in block


def test_class_constants_still_defined():
    """类常量保留：它们是默认值来源，删了会破坏零回归。"""
    src = ENV.read_text(encoding="utf-8")
    assert "LEAN_CHASE_DELTA_MPS = 0.8" in src
    assert "LEAN_CHASE_DEADBAND_M = 25.0" in src


def test_env_cfg_guard_not_dead_config(tmp_path):
    """新键必须在 check_env_cfg_effectiveness 的识别范围内（不是死配置）。"""
    import subprocess
    import sys
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_env_cfg_effectiveness.py")],
        capture_output=True, text=True, cwd=str(ROOT))
    assert r.returncode == 0, "配置守卫失败 ⇒ 新键可能被报成死配置"
    assert "所有被检查配置均无死配置" in (r.stdout + r.stderr)


def test_coupler_over_weight_is_configurable_zero_regression():
    """ADR-092：coupler_over_w 可配，默认=原常量 60（零回归），使用点读实例属性。"""
    src = ENV.read_text(encoding="utf-8")
    assert "config.get('coupler_over_w', COUPLER_OVER_W)" in src
    assert "COUPLER_OVER_W = 60.0" in src
    assert "-self.coupler_over_w * min(over, COUPLER_OVER_CAP)" in src
    assert "-COUPLER_OVER_W * min(over" not in src
