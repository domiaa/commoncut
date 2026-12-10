@echo off
REM Run from anywhere:  commoncut.bat cut "D:\Nests\10mm" -o "D:\Nests\10mm\CC"
set PYTHONPATH=%~dp0;%PYTHONPATH%
python -m commoncut %*
