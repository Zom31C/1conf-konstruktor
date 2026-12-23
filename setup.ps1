param(
    [string]$Forms = (Join-Path $PSScriptRoot '../bsl-trans-form'),
    [string]$Layouts = (Join-Path $PSScriptRoot '../mxl-1c-builder'),
    [string]$Python = '3.11',
    [string]$Skd = (Join-Path $PSScriptRoot '../skd-1c-builder')
)
$ErrorActionPreference = 'Stop'
function Resolve-KonstruktorDependency([string]$SourcePath, [string]$Wheel, [bool]$Explicit) {
    if (Test-Path -LiteralPath (Join-Path $SourcePath 'pyproject.toml')) {
        return (Resolve-Path -LiteralPath $SourcePath).Path
    }
    $bundled = Join-Path $PSScriptRoot "wheels/$Wheel"
    if (-not $Explicit -and (Test-Path -LiteralPath $bundled)) {
        return $bundled
    }
    throw "Missing Python project: $SourcePath"
}
$formsPath = Resolve-KonstruktorDependency $Forms 'bsl_trans_form-0.2.0-py3-none-any.whl' ($PSBoundParameters.ContainsKey('Forms'))
$layoutsPath = Resolve-KonstruktorDependency $Layouts 'mxlbuilder-0.2.0-py3-none-any.whl' ($PSBoundParameters.ContainsKey('Layouts'))
$skdPath = Resolve-KonstruktorDependency $Skd 'skd_1c_builder-1.0.0-py3-none-any.whl' ($PSBoundParameters.ContainsKey('Skd'))
Push-Location -LiteralPath $PSScriptRoot
try {
    if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
        if ($Python -eq '3.11' -and (Test-Path -LiteralPath '.runtime/python.exe')) {
            $Python = (Resolve-Path -LiteralPath '.runtime/python.exe').Path
        }
        uv venv --cache-dir .cache/uv --python $Python .venv
        if ($LASTEXITCODE) {throw 'uv venv failed'}
    }
    uv pip install --cache-dir .cache/uv --python .venv/Scripts/python.exe $formsPath $layoutsPath $skdPath -e .
    if ($LASTEXITCODE) {throw 'uv pip install failed'}
    if (-not (Test-Path -LiteralPath 'work')) {
        New-Item -ItemType Directory -Path 'work' | Out-Null
    }
    & ./.venv/Scripts/python.exe -I -X utf8 -m konstruktor doctor
    if ($LASTEXITCODE) {Write-Warning 'Check doctor output. Standalone build is available with --native.'}
} finally {
    Pop-Location
}
