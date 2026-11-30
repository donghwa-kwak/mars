# MARS 백업: DB(pg_dump)와 원본 파일을 OneDrive 백업 폴더로 복사합니다.
# 사용: PowerShell에서  .\scripts\backup.ps1
param(
  [string]$DataDir = "C:\mars\data",
  [string]$BackupDir = "$env:OneDrive\mars-backup"
)
$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMdd-HHmm"
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$dump = Join-Path $BackupDir "mars-db-$stamp.sql"
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
  docker compose exec -T db pg_dump -U mars -d mars --clean --if-exists | Out-File -Encoding utf8 $dump
  robocopy (Join-Path $DataDir "originals") (Join-Path $BackupDir "originals") /E /XO /NFL /NDL /NJH /NJS | Out-Null
  # 오래된 DB 백업은 최근 14개만 남긴다
  Get-ChildItem $BackupDir -Filter "mars-db-*.sql" | Sort-Object Name -Descending | Select-Object -Skip 14 | Remove-Item
  Write-Host "백업 완료: $dump"
} finally { Pop-Location }
