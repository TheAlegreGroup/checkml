@ECHO OFF
setlocal

REM Command file for Sphinx documentation.
pushd "%~dp0" || exit /b 1

if not defined SPHINXBUILD set "SPHINXBUILD=python -m sphinx"
set "SOURCEDIR=."
set "BUILDDIR=_build"
set "BUILDTARGET=%~1"

if not defined BUILDTARGET set "BUILDTARGET=help"
REM Accept "clear" as an alias for Sphinx's standard "clean" target.
if /I "%BUILDTARGET%" == "clear" set "BUILDTARGET=clean"
if /I "%BUILDTARGET%" == "setup" goto setup

%SPHINXBUILD% --version >NUL 2>NUL
if errorlevel 1 (
    echo.
    echo.Sphinx could not be run. Activate your Python environment and install
    echo.the documentation dependencies from the docs folder:
    echo.
    echo.    make setup
    echo.
    echo.You can also set SPHINXBUILD to a different Sphinx build command.
    set "BUILDRESULT=1"
    goto end
)

%SPHINXBUILD% -M %BUILDTARGET% "%SOURCEDIR%" "%BUILDDIR%" %SPHINXOPTS% %O%
set "BUILDRESULT=%ERRORLEVEL%"
if /I "%BUILDTARGET%" == "help" (
    echo.
    echo.Additional targets:
    echo.  setup       to install documentation dependencies in the active environment
    echo.  clear       alias for clean
)
goto end

:setup
python -m pip install -r requirements.txt
set "BUILDRESULT=%ERRORLEVEL%"

:end
popd
exit /b %BUILDRESULT%
