@echo off
rem Воркер перестанет брать новые задачи (текущую доделает). Бот ответит "генератор на паузе".
cd /d %~dp0
type nul > paused.flag
echo Worker paused.
