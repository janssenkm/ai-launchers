# ==============================================================================
# ai-launchers.ps1 - Windows 运行时底座
# ==============================================================================
# 由 install.ps1 分发到 %USERPROFILE%\.config\ai-launchers\launchers\
# ==============================================================================

$Global:AiLaunchersHome = Join-Path $HOME '.config\ai-launchers'
$Global:AiLaunchersSecurityFile = Join-Path $Global:AiLaunchersHome 'security.env'
$Global:AiLaunchersLaunchers = Join-Path $Global:AiLaunchersHome 'launchers'

function Get-AiLaunchersSecret {
    param([Parameter(Mandatory = $true)][string]$Key)
    $envItem = Get-Item -Path "Env:\$Key" -ErrorAction SilentlyContinue
    if ($envItem -and $envItem.Value) { return $envItem.Value }
    $file = $Global:AiLaunchersSecurityFile
    if (-not (Test-Path $file)) { return $null }
    foreach ($line in (Get-Content -Path $file -ErrorAction SilentlyContinue)) {
        if ($line -match "^\s*(?:export\s+)?$([regex]::Escape($Key))\s*=\s*(.*)$") {
            $v = $Matches[1]
            $v = ($v -replace '\s+#.*$', '').Trim()
            if ($v.Length -ge 2) {
                $first = $v.Substring(0, 1)
                $last = $v.Substring($v.Length - 1, 1)
                if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
                    $v = $v.Substring(1, $v.Length - 2)
                }
            }
            if ($v) { return $v }
        }
    }
    return $null
}

function Set-AiLaunchersSecret {
    param([Parameter(Mandatory = $true)][string]$Key, [Parameter(Mandatory = $true)][string]$Value)
    $file = $Global:AiLaunchersSecurityFile
    New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
    $lines = @()
    if (Test-Path $file) { $lines = @(Get-Content -Path $file) }
    $found = $false
    $out = foreach ($line in $lines) {
        if ($line -match "^\s*(?:export\s+)?$([regex]::Escape($Key))\s*=") {
            $found = $true
            "$Key=`"$Value`""
        } else { $line }
    }
    if (-not $found) { $out += "$Key=`"$Value`"" }
    $out | Set-Content -Path $file -Encoding UTF8
    # 尽力收紧 ACL（Windows 上 chmod 语义有限，忽略失败）
    try {
        $acl = Get-Acl $file
        $acl.SetAccessRuleProtection($true, $false)
        Set-Acl -Path $file -AclObject $acl
    } catch { }
}

function ai-launchers-secret {
    param([string]$Action = 'list', [string]$Key)
    switch ($Action) {
        'list' {
            Write-Host "机密文件: $Global:AiLaunchersSecurityFile"
            if (Test-Path $Global:AiLaunchersSecurityFile) {
                Get-Content $Global:AiLaunchersSecurityFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } | ForEach-Object {
                    $k = ($_ -split '=', 2)[0].Trim()
                    $v = ($_ -split '=', 2)[1].Trim().Trim('"')
                    if ($v.Length -gt 8) { Write-Host ("  {0,-34} {1}...{2}" -f $k, $v.Substring(0, 4), $v.Substring($v.Length - 4)) }
                    elseif ($v) { Write-Host ("  {0,-34} ********" -f $k) }
                }
            }
        }
        'set' {
            if (-not $Key) { Write-Error "用法: ai-launchers-secret set <KEY>"; return }
            $v = Read-Host -Prompt "请输入 $Key 的值" -AsSecureString
            $plain = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto(
                [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($v))
            if ($plain) { Set-AiLaunchersSecret -Key $Key -Value $plain; Write-Host "已写入 $Key" -ForegroundColor Green }
        }
        default { Write-Host "用法: ai-launchers-secret [list|set <KEY>]" }
    }
}

function ai-launchers-status {
    Write-Host "ai-launchers (Windows)"
    Write-Host "  机密文件: $Global:AiLaunchersSecurityFile"
    Write-Host "  启动目录: $Global:AiLaunchersLaunchers"
    foreach ($tool in @('claude', 'codex', 'agy', 'opencode', 'zcode')) {
        $cmd = Get-Command $tool -ErrorAction SilentlyContinue
        if ($cmd) { Write-Host ("  {0,-10} 已就绪 ({1})" -f $tool, $cmd.Source) }
        else { Write-Host ("  {0,-10} 未检测到" -f $tool) -ForegroundColor Yellow }
    }
}
