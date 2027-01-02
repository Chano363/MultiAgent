' Hidden launcher for the default-off old-path full-route reproduction.
' Keeps one wsl.exe session attached for the whole batch so WSL cannot reclaim it.
Set sh = CreateObject("WScript.Shell")
sh.Run "wsl.exe -e bash /mnt/d/Code/MultiAgent/traffic_rl_project/scripts/probes/run_oldpath_fullroute_repro_20261220.sh", 0, False
