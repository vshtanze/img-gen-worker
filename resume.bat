@echo off
cd /d %~dp0
if exist paused.flag del paused.flag
echo Worker resumed.
