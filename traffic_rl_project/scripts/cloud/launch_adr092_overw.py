"""ADR-092 coupler_over_w=600 整程运行时自证启动器（红线2）。"""
import os, subprocess, sys, time
WSL_CMD = (
    "source /home/chano/miniconda3/etc/profile.d/conda.sh && conda activate traffic_rl && "
    "cd /mnt/d/Code/MultiAgent/traffic_rl_project && mkdir -p outputs/logs/adr092_runtime_selfproof && "
    "python scripts/probes/probe_gap_eff_scale_sweep.py "
    "--experiment configs/experiments/formation_ed_ab_3train_1plus108_w7edab_overw600.yaml "
    "--checkpoint outputs/checkpoints/formation_10kt_1plus108/w7edab_20261122_cloud/mappo_fleet_ep2_dec_ad2_cp_seed0.pt "
    "--max-steps 31500 --out outputs/logs/adr092_runtime_selfproof/full_w600.json "
    "> outputs/logs/adr092_runtime_selfproof/full_w600.log 2>&1"
)
def main():
    log = r"D:\Code\MultiAgent\traffic_rl_project\outputs\logs\adr092_runtime_selfproof\launcher_full.log"
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write("launch at %s\n" % time.strftime("%Y-%m-%dT%H:%M:%S")); f.flush()
        p = subprocess.Popen(["wsl.exe", "-e", "bash", "-lc", WSL_CMD])
        f.write("wsl pid=%s\n" % p.pid); f.flush()
        rc = p.wait()
        f.write("exited rc=%s at %s\n" % (rc, time.strftime("%Y-%m-%dT%H:%M:%S")))
    return 0
if __name__ == "__main__": sys.exit(main())
