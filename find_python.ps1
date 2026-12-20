# find_python.ps1 - prints candidate python.exe paths, one per line.
# Used by RobloxFix.bat when no Python is reachable via py / PATH.
#   (no args)  fast sources: py launcher, registry, PATH, known folders on ALL drives
#   -Wide      deep breadth-first scan of ALL drives (time limited per drive)
param([switch]$Wide)

$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)

$script:seen = @{}

function Emit([string]$p) {
    if ([string]::IsNullOrWhiteSpace($p)) { return }
    $p = $p.Trim().Trim('"')
    try { $f = Get-Item -LiteralPath $p -Force -ErrorAction Stop } catch { return }
    if ($f.PSIsContainer) { return }
    if ($f.Length -lt 10000) { return }          # Microsoft Store stub = 0 bytes
    $k = $f.FullName.ToLowerInvariant()
    if ($script:seen.ContainsKey($k)) { return }
    $script:seen[$k] = 1
    Write-Output $f.FullName
}

function Get-Drives {
    [IO.DriveInfo]::GetDrives() |
        Where-Object { $_.IsReady -and ($_.DriveType -eq 'Fixed' -or $_.DriveType -eq 'Removable') } |
        ForEach-Object { $_.RootDirectory.FullName }
}

function Version-Key($path) {
    $n = Split-Path (Split-Path $path -Parent) -Leaf
    $d = ($n -replace '\D', '')
    if ($d) { try { return [int]$d } catch {} }
    return 0
}

function Emit-Glob([string]$pattern) {
    $items = @(Get-ChildItem -Path $pattern -Force -ErrorAction SilentlyContinue)
    $items | Sort-Object { Version-Key $_.FullName } -Descending | ForEach-Object { Emit $_.FullName }
}

# ------------------------------------------------------------------
if (-not $Wide) {
    # 1) py launcher
    $py = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($py) {
        foreach ($pyArgs in @('-0p', '--list-paths')) {
            foreach ($line in (& $py.Source $pyArgs 2>$null)) {
                if ($line -match '([A-Za-z]:\\.+?\.exe)') { Emit $Matches[1] }
            }
        }
    }

    # 2) registry (HKLM + HKCU, 64/32-bit views)
    $regRoots = @(
        'HKLM:\SOFTWARE\Python\PythonCore',
        'HKLM:\SOFTWARE\WOW6432Node\Python\PythonCore',
        'HKCU:\SOFTWARE\Python\PythonCore',
        'HKLM:\SOFTWARE\Python\ContinuumAnalytics',
        'HKCU:\SOFTWARE\Python\ContinuumAnalytics'
    )
    foreach ($root in $regRoots) {
        foreach ($k in @(Get-ChildItem -Path $root -ErrorAction SilentlyContinue)) {
            $ip = Get-ItemProperty -Path ("$($k.PSPath)\InstallPath") -ErrorAction SilentlyContinue
            if (-not $ip) { continue }
            if ($ip.ExecutablePath) { Emit $ip.ExecutablePath }
            $base = $ip.'(default)'
            if (-not $base) { $base = $ip.'(Default)' }
            if ($base) { Emit (Join-Path $base 'python.exe') }
        }
    }

    # 3) PATH
    foreach ($name in 'python', 'python3') {
        foreach ($c in @(Get-Command $name -All -CommandType Application -ErrorAction SilentlyContinue)) {
            Emit $c.Source
        }
    }

    # 4) known folders on ALL drives
    foreach ($d in Get-Drives) {
        Emit-Glob "${d}Python*\python.exe"
        Emit-Glob "${d}Program Files\Python*\python.exe"
        Emit-Glob "${d}Program Files (x86)\Python*\python.exe"
        Emit-Glob "${d}Program Files\*\Python*\python.exe"
        Emit-Glob "${d}Programs\Python*\python.exe"
        Emit-Glob "${d}Soft*\Python*\python.exe"
        Emit-Glob "${d}Games\Python*\python.exe"
        foreach ($n in 'Anaconda3', 'anaconda3', 'Miniconda3', 'miniconda3', 'WinPython*', 'WPy64*') {
            Emit-Glob "${d}$n\python.exe"
            Emit-Glob "${d}$n\*\python.exe"
        }
        Emit "${d}PortableApps\PythonPortable\App\Python\python.exe"
        Emit "${d}msys64\mingw64\bin\python.exe"
    }

    # 5) per-user installs (current user + all profiles on C:)
    if ($env:LOCALAPPDATA) {
        Emit-Glob (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python*\python.exe')
        Emit-Glob (Join-Path $env:LOCALAPPDATA 'Python\pythoncore-*\python.exe')
        Emit (Join-Path $env:LOCALAPPDATA 'Python\bin\python.exe')
    }
    if ($env:USERPROFILE) {
        foreach ($n in 'anaconda3', 'miniconda3') { Emit (Join-Path $env:USERPROFILE "$n\python.exe") }
        Emit-Glob (Join-Path $env:USERPROFILE 'scoop\apps\python*\current\python.exe')
        Emit-Glob (Join-Path $env:USERPROFILE '.pyenv\pyenv-win\versions\*\python.exe')
    }
    $usersRoot = if ($env:USERPROFILE) { Split-Path -Parent $env:USERPROFILE } else { Join-Path $env:SystemDrive 'Users' }
    if ($usersRoot) {
        Emit-Glob (Join-Path $usersRoot '*\AppData\Local\Programs\Python\Python*\python.exe')
        Emit-Glob (Join-Path $usersRoot '*\AppData\Local\Python\pythoncore-*\python.exe')
        Emit-Glob (Join-Path $usersRoot '*\AppData\Local\Python\bin\python.exe')
        Emit-Glob (Join-Path $usersRoot '*\anaconda3\python.exe')
        Emit-Glob (Join-Path $usersRoot '*\miniconda3\python.exe')
    }
    exit 0
}

# ------------------------------------------------------------------
# -Wide : breadth-first scan of every drive for python.exe
$maxDepth = 6
$secondsPerDrive = 20
$skip = @('windows', 'winsxs', '$recycle.bin', 'system volume information', 'node_modules',
          '.git', '.hg', '.svn', '__pycache__', 'temp', 'tmp', 'cache', 'caches', 'logs',
          'recovery', 'boot', 'efi', 'config.msi', 'documents and settings')

foreach ($drive in Get-Drives) {
    $sw = [Diagnostics.Stopwatch]::StartNew()
    $q = New-Object System.Collections.Generic.Queue[object]
    $q.Enqueue(@($drive, 0))
    while ($q.Count -gt 0) {
        if ($sw.Elapsed.TotalSeconds -gt $secondsPerDrive) { break }
        $cur = $q.Dequeue(); $dir = $cur[0]; $depth = $cur[1]
        try {
            foreach ($f in [IO.Directory]::EnumerateFiles($dir, 'python.exe')) { Emit $f }
        } catch {}
        if ($depth -ge $maxDepth) { continue }
        try {
            foreach ($s in [IO.Directory]::EnumerateDirectories($dir)) {
                $name = [IO.Path]::GetFileName($s).ToLowerInvariant()
                if ($skip -contains $name) { continue }
                try {
                    if (([IO.File]::GetAttributes($s) -band [IO.FileAttributes]::ReparsePoint) -ne 0) { continue }
                } catch { continue }
                $q.Enqueue(@($s, ($depth + 1)))
            }
        } catch {}
    }
}
exit 0
