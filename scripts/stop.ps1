# Stops the sorter's background parts: whatever listens on its two ports (8000 and 5173).
$stopped = 0
foreach ($port in 8000, 5173) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique | ForEach-Object {
            # also stop the process that started it (the npm or Python launcher), so nothing is left behind
            $parent = (Get-CimInstance Win32_Process -Filter "ProcessId=$_" -ErrorAction SilentlyContinue).ParentProcessId
            Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue
            if ($parent) {
                $p = Get-Process -Id $parent -ErrorAction SilentlyContinue
                if ($p -and $p.ProcessName -in "cmd", "node", "python") { Stop-Process -Id $parent -Force -ErrorAction SilentlyContinue }
            }
            $stopped++
        }
}
if ($stopped) { Write-Host "The PDF sorter has been stopped." } else { Write-Host "The PDF sorter was not running." }
Start-Sleep -Seconds 2  # time to read the message before this window closes
