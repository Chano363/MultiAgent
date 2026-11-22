"""ADR-091 追距扫描探针的 Windows 侧启动器（红线 2：长跑脱离 IDE 进程树）。

用法：python scripts/cloud/launch_adr091_chase.py
"""
import os
import subprocess
import sys
import time

WSL_CMD = (
    "source /home/chano/miniconda3/etc/profile.d/conda.sh && "
    "conda activate traffic_rl && "
    "cd /mnt/d/Code/MultiAgent/traffic_rl_project && "
    "mkdir -p outputs/logs/adr091_chase_sweep && "
    "python scripts/probes/probe_chase_sweep.py "
    "--checkpoint outputs/checkpoints/formation_10kt_1plus108/"
    "w7edab_20261122_cloud/mappo_fleet_ep2_dec_ad2_cp_seed0.pt "
    "--experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab.yaml "
    "--max-steps 31500 --only chase_off_lead5,lead2_chaseoff,lead0_chaseoff,leadneg_chaseoff "
    "--out outputs/logs/adr091_chase_sweep/chase_sweep_leadyield.json "
    "> outputs/logs/adr091_chase_sweep/chase_leadyield_run.log 2>&1"
)


def main():
    log = (r"D:\Code\MultiAgent\traffic_rl_project\outputs\logs\adr091_chase_sweep"
           r"\chase_launcher.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write("launch at %s\n" % time.strftime("%Y-%m-%dT%H:%M:%S"))
        f.flush()
        p = subprocess.Popen(["wsl.exe", "-e", "bash", "-lc", WSL_CMD])
        f.write("wsl pid=%s\n" % p.pid)
        f.flush()
        rc = p.wait()
        f.write("exited rc=%s at %s\n" % (rc, time.strftime("%Y-%m-%dT%H:%M:%S")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
