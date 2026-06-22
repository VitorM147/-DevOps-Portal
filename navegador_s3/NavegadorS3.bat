@echo off
title Navegador S3 - Vitor Moreira dos Santos
chcp 65001 >nul 2>&1
echo.
echo ============================================
echo  Navegador S3
echo  Criado por Vitor Moreira dos Santos
echo ============================================
echo.
powershell -ExecutionPolicy Bypass -NoProfile -File "%~dp0download-s3.ps1"
pause
