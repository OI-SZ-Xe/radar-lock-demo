@echo off
chcp 65001 >nul
setlocal
set PI=%1
if "%PI%"=="" set PI=192.168.10.13
echo [1/3] 检查本机密钥...
if not exist "%USERPROFILE%\.ssh\id_ed25519" (
  ssh-keygen -t ed25519 -N "" -f "%USERPROFILE%\.ssh\id_ed25519" -C "admin@%COMPUTERNAME%"
) else (
  echo     已存在 %USERPROFILE%\.ssh\id_ed25519
)
ssh-keyscan -H %PI% 2>nul >> "%USERPROFILE%\.ssh\known_hosts"
echo [2/3] 把公钥写到树莓派（这一步会要你输一次树莓派密码）...
type "%USERPROFILE%\.ssh\id_ed25519.pub" | ssh -o StrictHostKeyChecking=accept-new xhl@%PI% "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
if errorlevel 1 ( echo     失败：密码错、用户名不是 xhl、或者 sshd 没开 & exit /b 1 )
echo [3/3] 验证免密登录...
ssh -o BatchMode=yes xhl@%PI% "echo 免密成功: $(whoami)@$(hostname); ls -la ~ | head -20"
endlocal