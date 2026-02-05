# Watcher
Создать автозапуск (1 раз)
schtasks /Create /F /TN "LoadMedia-Watcher" /SC ONSTART /RU SYSTEM /RL HIGHEST /TR "cmd /c cd /d D:\LoadMedia && D:\LoadMedia\venv\Scripts\python.exe watcher_loadmedia.py start"

Посмотреть задачи (чтобы не плодить)
schtasks /Query /FO LIST | Select-String LoadMedia

## запуск
python watcher.py start

## остановка
python watcher.py stop

## статус
python watcher.py status

## Включить / отключить автозапуск
отключить
schtasks /Change /TN "LoadMedia-Watcher" /DISABLE

включить
schtasks /Change /TN "LoadMedia-Watcher" /ENABLE

Удалить задачу
schtasks /Delete /F /TN "LoadMedia-Watcher"