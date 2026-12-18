@echo off
setlocal EnableExtensions

rem ============================================================
rem  AVDeck skeleton builder
rem  Target : I:\AVDeck
rem  Action : create folders + empty placeholder files only.
rem  Safe to re-run : existing files are NOT overwritten.
rem ============================================================

set "ROOT=I:\AVDeck"

if not exist "%ROOT%" mkdir "%ROOT%"
if not exist "%ROOT%" (
    echo [FAIL] Could not create "%ROOT%" - check the I: drive.
    pause
    exit /b 1
)

echo [1/4] Creating directory tree...

for %%D in (
    "hub\src\ui\components"
    "hub\src\ui\styles"
    "hub\src\core"
    "hub\src\config\schema"
    "hub\src\utils"
    "hub\tests"
    "apps\captiona"
    "apps\isola"
    "apps\transcod"
    "apps\siphon"
    "apps\midia"
    "shared\data\projects"
    "shared\data\cache"
    "shared\data\exports"
    "shared\data\logs"
    "shared\templates"
    "shared\resources\icons"
    "shared\resources\fonts"
    "shared\resources\media"
    "build\dist"
    "build\spec"
    "build\temp"
    "docs"
) do (
    if not exist "%ROOT%\%%~D" mkdir "%ROOT%\%%~D"
)

echo [2/4] Creating placeholder source files...

for %%F in (
    "hub\src\main.py"
    "hub\src\ui\main_window.py"
    "hub\src\ui\theme_manager.py"
    "hub\src\ui\components\app_card.py"
    "hub\src\ui\components\settings_panel.py"
    "hub\src\ui\components\file_transfer_widget.py"
    "hub\src\core\app_manager.py"
    "hub\src\core\config_manager.py"
    "hub\src\core\file_transfer.py"
    "hub\src\core\app_registry.py"
    "hub\src\config\hub.json"
    "hub\src\config\theme.json"
    "hub\src\config\schema\hub_schema.json"
    "hub\src\config\schema\app_schema.json"
    "hub\src\utils\path_resolver.py"
    "hub\src\utils\logger.py"
    "hub\src\utils\validators.py"
    "hub\requirements.txt"
    "hub\tests\test_config_manager.py"
    "hub\tests\test_app_manager.py"
    "hub\tests\test_file_transfer.py"
    "shared\templates\app_config_template.json"
    "shared\templates\project_template.json"
) do (
    if not exist "%ROOT%\%%~F" type nul > "%ROOT%\%%~F"
)

echo [3/4] Writing VERSION file...

if not exist "%ROOT%\VERSION" (
    > "%ROOT%\VERSION" echo 0.1.0
)

echo [4/4] Done.
echo.
echo Skeleton created at: %ROOT%
echo (Folder count check:)
dir /ad /b "%ROOT%"

endlocal
