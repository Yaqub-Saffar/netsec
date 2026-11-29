# collect-netstat.ps1 —— 连接快照采集器（20241422 穆弈涵）
# 用途：不依赖管理员权限，每 N 秒用 netstat -ano 拍一次「当前连接表」，落成 CSV。
#      轮询间隔可设到 2 秒，足以还原 60 秒级心跳（实验四的 60 秒轮询精度不够）。
# 用法：
#   .\collect-netstat.ps1 -OutFile .\data\raw\baseline\conn.csv -IntervalSec 2 -DurationMin 180 -Tag baseline
# 输出字段：Time, Seq, Proto, LocalAddr, LocalPort, RemoteAddr, RemotePort, State, Pid, Process, Tag
# 注意：这里记的是「快照」，同一个连接会被反复记录；后续要用 sessions.py 按本地端口去重还原。

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutFile,
    [int]$IntervalSec = 2,
    [double]$DurationMin = 5,
    [string]$Tag = "run"
)

$ErrorActionPreference = "Stop"
$outDir = Split-Path -Parent $OutFile
if ($outDir -and -not (Test-Path $outDir)) { New-Item -ItemType Directory -Force -Path $outDir | Out-Null }

$sw = [Diagnostics.Stopwatch]::StartNew()
$deadline = $DurationMin * 60
$writer = New-Object System.IO.StreamWriter($OutFile, $false, (New-Object System.Text.UTF8Encoding($false)))
$writer.WriteLine("Time,Seq,Proto,LocalAddr,LocalPort,RemoteAddr,RemotePort,State,Pid,Process,Tag")

$procCache = @{}
function Get-ProcName([int]$procId) {
    if ($procCache.ContainsKey($procId)) { return $procCache[$procId] }
    $name = "?"
    try {
        $p = Get-Process -Id $procId -ErrorAction Stop
        $name = $p.ProcessName
    } catch { }
    $procCache[$procId] = $name
    return $name
}

function Split-Endpoint([string]$ep) {
    # 支持 1.2.3.4:80 与 [::1]:80 两种写法
    if ($ep.StartsWith("[")) {
        $i = $ep.LastIndexOf("]")
        $addr = $ep.Substring(1, $i - 1)
        $port = $ep.Substring($i + 2)
        return @($addr, $port)
    }
    $i = $ep.LastIndexOf(":")
    if ($i -lt 0) { return @($ep, "0") }
    return @($ep.Substring(0, $i), $ep.Substring($i + 1))
}

$seq = 0
$rows = 0
try {
    while ($sw.Elapsed.TotalSeconds -lt $deadline) {
        $seq++
        $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss.fff"
        $lines = & netstat -ano 2>$null
        foreach ($ln in $lines) {
            $t = $ln.Trim()
            if (-not ($t -match '^(TCP|UDP)\s')) { continue }
            $parts = $t -split '\s+'
            if ($parts.Count -lt 4) { continue }
            $proto = $parts[0]
            $local = $parts[1]
            $remote = $parts[2]
            if ($parts.Count -ge 5) {
                $state = $parts[3]
                $procId = $parts[4]
            } else {
                $state = ""
                $procId = $parts[3]
            }
            $lp = Split-Endpoint $local
            $rp = Split-Endpoint $remote
            $pn = Get-ProcName ([int]$procId)
            $writer.WriteLine("$ts,$seq,$proto,$($lp[0]),$($lp[1]),$($rp[0]),$($rp[1]),$state,$procId,$pn,$Tag")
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
