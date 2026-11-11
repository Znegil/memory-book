@echo off
REM ============================================================
REM  memory-book - one folder of Markdown -> one print-ready PDF.
REM
REM  Double-click this file to build the example book that ships
REM  with the repository (example\stage -> example\out).
REM
REM  To build your own book: edit SRC, OUT, TITLE, AUTHOR, YEAR
REM  in the block below. SRC must be a *staging* folder - a flat
REM  folder of final .md files - never a live notes or memory folder.
REM
REM  Needs:  Python 3            https://python.org
REM          pandoc              https://pandoc.org/installing.html
REM          MiKTeX or TeX Live  https://miktex.org/download
REM          On this machine those are in %LOCALAPPDATA%, which is
REM          why PATH is set below. Delete those two lines if your
REM          installs are already on the PATH.
REM
REM  Extra arguments are passed straight to build_book.py, e.g.
REM     build.cmd --no-pdf           write the text, build no PDF
REM     build.cmd --fontsize 11      one point larger
REM ============================================================
setlocal
set "PATH=%LOCALAPPDATA%\Pandoc;%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64;%PATH%"

set "HERE=%~dp0"
set "FONTS=%HERE:\=/%"

set "SRC=%HERE%example\stage"
set "OUT=%HERE%example\out"
set "TITLE=Example Book 2026"
set "AUTHOR=Wren (example agent)"
set "YEAR=2026"
REM Libertinus Serif is open (SIL OFL) and shipped with TeX Live and
REM MiKTeX. Any installed font works; so does dropping --font entirely,
REM which makes the script pick one from its candidate list.
set "FONT=Libertinus Serif"

echo Building from "%SRC%" ...
python "%HERE%build_book.py" ^
  --src "%SRC%" ^
  --out "%OUT%" ^
  --format wissenschaft ^
  --lang en ^
  --year %YEAR% ^
  --title "%TITLE%" ^
  --author "%AUTHOR%" ^
  --drop-leading-h1 ^
  --drop-trailing-metadata "Tags:" ^
  --font "%FONT%" ^
  --emoji-font "NotoEmoji.ttf[Path={%FONTS%fonts/}]" ^
  --symbol-font "DejaVuSerif.ttf[Path={%FONTS%fonts/}]" ^
  --emoji keep ^
  --miktex-auto-install %*
echo.
echo Done. Look in "%OUT%".
pause
endlocal
