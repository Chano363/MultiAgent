Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash -lc ""TAG_OVERRIDE=stage2_2x2h_20261209_seed100_c CELLS_OVERRIDE='residual_scratch direct_bc direct_scratch' bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/local/run_stage2_seed100.sh""", 0, False
