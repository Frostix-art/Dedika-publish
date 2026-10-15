# Verificador de seguridad del repo. Lo corren los hooks de git antes de commit y push.
# Uso manual:  powershell -File verificar.ps1 -Modo commit   |   -Modo push
param([ValidateSet("commit","push")][string]$Modo = "commit")

$root = (git rev-parse --show-toplevel) 2>$null
if (-not $root) { Write-Host "No es un repositorio git." -ForegroundColor Red; exit 1 }
Set-Location $root
$fallos = New-Object System.Collections.ArrayList

# 1) Archivos imprescindibles del backend y del despliegue
$requeridos = "server.py","super_gema.py","gema_nueva.py","db.py","auth.py","requirements.txt","Procfile","railway.json","package.json","vite.config.js","static_dist/index.html"
foreach ($f in $requeridos) {
    if (-not (Test-Path $f)) { [void]$fallos.Add("Falta el archivo imprescindible: $f") }
}

# 2) Borrados peligrosos en lo que se va a subir
if ($Modo -eq "commit") { $borrados = git diff --cached --name-only --diff-filter=D }
else { $borrados = git diff --name-only --diff-filter=D origin/main HEAD }
foreach ($b in $borrados) {
    if ($b -match "static_dist/assets/") { continue }
    if ($b -match "\.py$" -or $b -match "^(requirements\.txt|Procfile|railway\.json|package\.json|vite\.config\.js)$" -or $b -match "^static_dist/") {
        [void]$fallos.Add("Se esta BORRANDO: $b")
    }
}

# 3) Todos los .py de la raiz deben compilar
foreach ($py in Get-ChildItem -Path $root -Filter *.py -File) {
    python -m py_compile $py.FullName 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { [void]$fallos.Add("No compila: $($py.Name)") }
}

# 4) Claves o contrasenas escritas en lo que se va a commitear
if ($Modo -eq "commit") {
    $anadidas = git diff --cached -U0 -- src server.py gema_nueva.py super_gema.py auth.py |
        Select-String -Pattern "^\+.*(password|passwd|secret|token|api_?key)\s*[:=]\s*[`"'][^`"']{6,}[`"']" -CaseSensitive:$false
    foreach ($a in $anadidas) {
        [void]$fallos.Add("Posible clave escrita en el codigo: " + $a.Line.Trim())
    }
}

# 5) Solo en push: el frontend debe compilar y static_dist debe estar commiteado
if ($Modo -eq "push" -and $fallos.Count -eq 0) {
    Write-Host "Compilando el frontend (npm run build)..." -ForegroundColor Cyan
    npm run build 2>&1 | Out-Null
    if ($LASTEXITCODE -ne 0) { [void]$fallos.Add("npm run build fallo") }
    $sucio = git status --porcelain -- static_dist
    if ($sucio) { [void]$fallos.Add("static_dist cambio al compilar y NO esta en el commit. Haz git add static_dist y commit.") }
}

if ($fallos.Count -gt 0) {
    Write-Host ""
    Write-Host "BLOQUEADO por verificar.ps1 ($Modo):" -ForegroundColor Red
    foreach ($f in $fallos) { Write-Host "  - $f" -ForegroundColor Red }
    Write-Host "Revisa lo anterior. Si de verdad es intencional: git commit/push --no-verify" -ForegroundColor Yellow
    exit 1
}
Write-Host "verificar.ps1 ($Modo): todo en orden." -ForegroundColor Green
exit 0
