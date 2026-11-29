# collect-netstat.ps1 —— 连接快照采集器 v2（20241422 穆弈涵）
# 用途：不依赖管理员权限，每 N 秒用 netstat -ano 拍一次「当前连接表」，落成 CSV。
#      v2 增加进程路径、父进程 PID 与父进程名（CIM 批量查询，比逐个 Get-Process 快）。
# 用法：
#   .\collect-netstat.ps1 -OutFile .\data\raw\baseline\conn.csv -IntervalSec 2 -DurationMin 120 -Tag baseline
# 输出字段：
#   Time,Seq,Proto,LocalAddr,LocalPort,RemoteAddr,RemotePort,State,Pid,Process,Path,ParentPid,ParentName,Tag
# 注意：这里记的是「快照」，同一连接会被反复记录；后续用 sessions.py 按本地端口去重还原。

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutFile,
    [int]$IntervalSec = 2,
    [double]$DurationMin = 5,
    [string]$Tag = "run",
    [int]$ProcMapEvery = 5
)

$ErrorActionPreference = "Stop"
$outDir = Split-Path -Parent $OutFile
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }

$sw = [Diagnostics.Stopwatch]::StartNew()
$deadline = $DurationMin * 60
$writer = New-Object System.IO.StreamWriter($OutFile, $false, (New-Object System.Text.UTF8Encoding($false)))
$writer.WriteLine("Time,Seq,Proto,LocalAddr,LocalPort,RemoteAddr,RemotePort,State,Pid,Process,Path,ParentPid,ParentName,Tag")

function Split-Endpoint([string]$ep) {
    if ($ep.StartsWith("[")) {
        $i = $ep.LastIndexOf("]")
        return @($ep.Substring(1, $i - 1), $ep.Substring($i + 2))
    }
    $i = $ep.LastIndexOf(":")
    if ($i -lt 0) { return @($ep, "0") }
    return @($ep.Substring(0, $i), $ep.Substring($i + 1))
}

function Get-ProcMap {
    $map = @{}
    try {
        foreach ($p in (Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)) {
            $map[[int]$p.ProcessId] = $p
        }
    } catch { }
    return $map
}

$seq = 0
$rows = 0
try {
    while ($sw.Elapsed.TotalSeconds -lt $deadline) {
        $seq++
        $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss.fff"
        if (($seq - 1) % $ProcMapEvery -eq 0) { $pmap = Get-ProcMap }
        $lines = & netstat -ano 2>$null
        foreach ($ln in $lines) {
            $t = $ln.Trim()
            if (-not ($t -match '^(TCP|UDP)\s')) { continue }
            $parts = $t -split '\s+'
            if ($parts.Count -lt 4) { continue }
            $proto = $parts[0]; $local = $parts[1]; $remote = $parts[2]
            if ($parts.Count -ge 5) { $state = $parts[3]; $procId = $parts[4] }
            else { $state = ""; $procId = $parts[3] }
            $lp = Split-Endpoint $local
            $rp = Split-Endpoint $remote

            $pidInt = 0
            [void][int]::TryParse($procId, [ref]$pidInt)
            $pname = "?"; $ppath = ""; $ppid = ""; $parentName = ""
            $obj = $pmap[$pidInt]
            if ($obj) {
                if ($obj.Name) { $pname = $obj.Name -replace "\.exe$", "" }
                if ($obj.ExecutablePath) { $ppath = $obj.ExecutablePath }
                $ppid = [string]$obj.ParentProcessId
                $parent = $pmap[[int]$obj.ParentProcessId]
                if ($parent -and $parent.Name) { $parentName = $parent.Name -replace "\.exe$", "" }
            }

            $writer.WriteLine("$ts,$seq,$proto,$($lp[0]),$($lp[1]),$($rp[0]),$($rp[1]),$state,$procId,$pname,$ppath,$ppid,$parentName,$Tag")
            $rows++
        }
        $writer.Flush()
        Start-Sleep -Seconds $IntervalSec
    }
}
finally {
    $writer.Close()
}

Write-Host ("done: {0} snapshots, {1} rows, {2:0.0} s, file={3}" -f $seq, $rows, $sw.Elapsed.TotalSeconds, $OutFile)
