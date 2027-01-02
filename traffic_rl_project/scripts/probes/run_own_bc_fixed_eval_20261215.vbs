' Hidden launcher for own-BC vs own-ep15 fixed-60 local evaluation batch.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/run_own_bc_fixed_eval_20261215.sh", 0, False
