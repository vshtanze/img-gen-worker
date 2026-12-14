@echo off
rem Worker stops taking new tasks (finishes the current one). The bot replies "generator paused".
cd /d %~dp0
type nul > paused.flag
echo Worker paused.
