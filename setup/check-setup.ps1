# Hackathon laptop check (Windows PowerShell). Run:  powershell -ExecutionPolicy Bypass -File .\check-setup.ps1
# Prints what is installed and what is missing. Changes nothing.

$tools = @(
  @{ name = "git";    cmd = "git --version" },
  @{ name = "gh";     cmd = "gh --version" },
  @{ name = "node";   cmd = "node --version" },
  @{ name = "npm";    cmd = "npm --version" },
  @{ name = "python"; cmd = "python --version" },
  @{ name = "uv";     cmd = "uv --version" },
  @{ name = "claude"; cmd = "claude --version" }
)

Write-Host "`n== Tools ==" -ForegroundColor Cyan
foreach ($t in $tools) {
  $exe = $t.cmd.Split(" ")[0]
  if (Get-Command $exe -ErrorAction SilentlyContinue) {
    try { $v = (Invoke-Expression $t.cmd 2>$null | Select-Object -First 1) } catch { $v = "?" }
    Write-Host ("[OK]      {0,-7} {1}" -f $t.name, $v) -ForegroundColor Green
  } else {
    Write-Host ("[MISSING] {0}" -f $t.name) -ForegroundColor Red
  }
}

Write-Host "`n== Claude Code helpers (code intelligence for the typescript-lsp / pyright-lsp plugins) ==" -ForegroundColor Cyan
$helpers = @(
  @{ name = "typescript-language-server"; cmd = "typescript-language-server --version" },
  @{ name = "pyright";                    cmd = "pyright --version" }
)
foreach ($h in $helpers) {
  $exe = $h.cmd.Split(" ")[0]
  if (Get-Command $exe -ErrorAction SilentlyContinue) {
    try { $v = (Invoke-Expression $h.cmd 2>$null | Select-Object -First 1) } catch { $v = "?" }
    Write-Host ("[OK]      {0,-27} {1}" -f $h.name, $v) -ForegroundColor Green
  } else {
    Write-Host ("[MISSING] {0}" -f $h.name) -ForegroundColor Red
  }
}
Write-Host "          install both: npm install -g typescript-language-server@6.1.0 typescript@6.0.3 pyright@1.1.414"

Write-Host "`n== Windows settings ==" -ForegroundColor Cyan
$utf8 = [Environment]::GetEnvironmentVariable("PYTHONUTF8", "User")
if ($utf8 -eq "1") { Write-Host "[OK]      PYTHONUTF8=1" -ForegroundColor Green }
else { Write-Host "[MISSING] PYTHONUTF8 (Python tools can crash on Bangla/Unicode output). Fix: setx PYTHONUTF8 1   then open a new terminal" -ForegroundColor Red }
$policy = Get-ExecutionPolicy -Scope CurrentUser
if ($policy -eq "Restricted" -or $policy -eq "Undefined") {
  $eff = Get-ExecutionPolicy
  if ($eff -eq "Restricted") { Write-Host "[MISSING] PowerShell blocks npm/npx scripts. Fix: Set-ExecutionPolicy RemoteSigned -Scope CurrentUser" -ForegroundColor Red }
  else { Write-Host "[OK]      execution policy $eff" -ForegroundColor Green }
} else { Write-Host "[OK]      execution policy $policy" -ForegroundColor Green }
$npmMajor = 0; try { $npmMajor = [int]((npm --version).Split(".")[0]) } catch {}
if ($npmMajor -ge 11) { Write-Host "[OK]      npm 11+ (supports min-release-age in frontend/.npmrc)" -ForegroundColor Green }
else { Write-Host "[MISSING] npm 11+. Fix: npm install -g npm@11" -ForegroundColor Red }

Write-Host "`n== Git identity (must match your GitHub account so commits count as yours) ==" -ForegroundColor Cyan
$gn = git config --global user.name
$ge = git config --global user.email
if ($gn -and $ge) { Write-Host "[OK]      $gn <$ge>" -ForegroundColor Green }
else { Write-Host "[MISSING] run: git config --global user.name 'Your Name'; git config --global user.email 'you@github-email'" -ForegroundColor Red }

Write-Host "`n== GitHub CLI login ==" -ForegroundColor Cyan
if (Get-Command gh -ErrorAction SilentlyContinue) {
  gh auth status *> $null
  if ($LASTEXITCODE -eq 0) { Write-Host "[OK]      gh is logged in" -ForegroundColor Green }
  else { Write-Host "[MISSING] gh is not logged in: run  gh auth login" -ForegroundColor Red }
} else { Write-Host "[MISSING] gh not installed" -ForegroundColor Red }

Write-Host "`n== Internet to the AI APIs ==" -ForegroundColor Cyan
foreach ($u in @("https://api.anthropic.com", "https://generativelanguage.googleapis.com", "https://api.groq.com", "https://registry.npmjs.org", "https://pypi.org")) {
  try { $null = Invoke-WebRequest -Uri $u -Method Head -TimeoutSec 8 -UseBasicParsing -ErrorAction Stop; Write-Host "[OK]      $u" -ForegroundColor Green }
  catch {
    if ($_.Exception.Response) { Write-Host "[OK]      $u (reachable)" -ForegroundColor Green }
    else { Write-Host "[FAIL]    $u" -ForegroundColor Red }
  }
}
Write-Host ""
