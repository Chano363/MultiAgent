param(
    [Parameter(Mandatory=$true)][string]$Evidence,
    [Parameter(Mandatory=$true)][ValidateSet('check')][string]$Mode
)
$ErrorActionPreference = 'Stop'
$started = Get-Date
$rc = 1
try {
    $info = Get-Content -LiteralPath "$Evidence\inputs.json" -Raw -Encoding UTF8 |
        ConvertFrom-Json
    $evidenceWsl = (& wsl.exe -e wslpath -u $Evidence).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Cannot translate evidence path' }
    $output = & wsl.exe --cd $info.runtime -e /home/chano/miniconda3/envs/traffic_rl/bin/python `
        -u scripts/local/stage1a_run.py --guard-check --evidence $evidenceWsl
    $rc = $LASTEXITCODE
    $receipt = ($output -join "`n") | ConvertFrom-Json
    if ($receipt.writer -ne 'stage1a_guard' -or $receipt.rc -ne $rc) {
        throw 'Guard receipt/result mismatch'
    }
    # The WSL guard is the sole heartbeat writer. Neither this wrapper nor a
    # launcher may fabricate one. Task Scheduler waits for this actual result.
    $record = [ordered]@{
        started_at=$started.ToString('o'); finished_at=(Get-Date).ToString('o')
        rc=$rc; receipt=$receipt; wrapper=$PSCommandPath
        wrapper_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash
    }
    $record | ConvertTo-Json -Depth 10 -Compress |
        Add-Content -LiteralPath "$Evidence\guard_task_runs.jsonl" -Encoding UTF8
} catch {
    [ordered]@{started_at=$started.ToString('o'); finished_at=(Get-Date).ToString('o')
        rc=1; error=$_.Exception.Message; wrapper=$PSCommandPath} |
        ConvertTo-Json -Compress |
        Add-Content -LiteralPath "$Evidence\guard_task_runs.jsonl" -Encoding UTF8
    $rc = 1
}
exit $rc
