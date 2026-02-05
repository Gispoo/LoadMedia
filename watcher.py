import os
import sys
import time
import signal
import subprocess
from datetime import datetime, date, timedelta
from urllib import request, parse, error as urlerror

# ====== НАСТРОЙКИ (под твою структуру) ======
WATCHER_PID_FILE = "watcher_loadmedia.pid"
BOT_PID_FILE = "loadmedia_bot.pid"

CHECK_INTERVAL = 10          # как часто проверять, жив ли бот
DAILY_OK_HOUR = 12           # ежедневный отчёт
BOT_SCRIPT = os.path.join("src", "main.py")
ENV_PATH = ".env"

# анти-дребезг
RESTART_WINDOW_MINUTES = 10
MAX_CRASHES_IN_WINDOW = 3

# логи
LOG_DIR = "logs"
WATCHER_LOG_FILE = os.path.join(LOG_DIR, "watcher_loadmedia.log")
BOT_PROC_LOG_FILE = os.path.join(LOG_DIR, "loadmedia.proc.log")
CRASH_TAIL_LINES = 50
# ===========================================


def load_env(env_path=ENV_PATH):
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key.strip(), value)


def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"{ts} [WATCHER] {msg}\n"
    os.makedirs(LOG_DIR, exist_ok=True)
    try:
        with open(WATCHER_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
    except OSError:
        pass
    try:
        print(line, end="")
    except Exception:
        pass


def send_telegram_message(text: str):
    token = os.getenv("TELEGRAM_TOKEN") or os.getenv("BOT_TOKEN") or os.getenv("TG_BOT_TOKEN")
    chat_id = os.getenv("ADMIN_CHAT_ID") or os.getenv("OWNER_CHAT_ID") or os.getenv("TG_ADMIN_CHAT_ID")

    if not token or not chat_id:
        log("Телеграм токен/чат не настроены (нужны BOT_TOKEN и ADMIN_CHAT_ID), сообщение не отправлено")
        return

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = {"chat_id": chat_id, "text": text, "disable_notification": False}
    data_bytes = parse.urlencode(data).encode("utf-8")
    req = request.Request(url, data=data_bytes, method="POST")

    try:
        with request.urlopen(req, timeout=10) as resp:
            resp.read()
        log("Отправлено сообщение в ТГ")
    except urlerror.URLError as e:
        log(f"Ошибка при отправке в ТГ: {e}")


def is_process_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False

    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            kernel32 = ctypes.windll.kernel32
            kernel32.OpenProcess.restype = wintypes.HANDLE

            handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, 0, int(pid))
            if handle:
                kernel32.CloseHandle(handle)
                return True
            return False
        except Exception:
            return False

    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def read_pid(path: str) -> int | None:
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            s = f.read().strip()
        return int(s) if s else None
    except (OSError, ValueError):
        return None


def write_pid(path: str, pid: int):
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(str(pid))
    except OSError as e:
        log(f"Не удалось записать PID в {path}: {e}")


def remove_pid(path: str):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError as e:
        log(f"Не удалось удалить PID файл {path}: {e}")


def tail_file(path: str, lines: int) -> str:
    if lines <= 0:
        return ""
    if not os.path.exists(path):
        return "(лог процесса ещё не создан)"
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = f.readlines()
        return "".join(data[-lines:]).strip()
    except OSError as e:
        return f"(не удалось прочитать лог: {e})"


def stop_process(pid: int):
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


def stop_bot_if_any():
    pid = read_pid(BOT_PID_FILE)
    if pid and is_process_alive(pid):
        log(f"Останавливаю бота, pid={pid}")
        stop_process(pid)
        time.sleep(1)
    remove_pid(BOT_PID_FILE)


def start_bot():
    python_exe = sys.executable
    script_path = os.path.abspath(BOT_SCRIPT)
    os.makedirs(LOG_DIR, exist_ok=True)

    # stdout/stderr в файл, чтобы “причина” была в уведомлении
    bot_log_f = open(BOT_PROC_LOG_FILE, "a", encoding="utf-8", buffering=1)

    kwargs = dict(
        stdout=bot_log_f,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        cwd=os.getcwd(),
        env=os.environ.copy(),
    )
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP

    log(f"LAUNCH BOT: {[python_exe, '-u', script_path]}")
    proc = subprocess.Popen([python_exe, "-u", script_path], **kwargs)
    write_pid(BOT_PID_FILE, proc.pid)
    log(f"Запущен бот, pid={proc.pid}")
    return proc


def watcher_loop():
    load_env()
    log("watcher_loadmedia запущен (loop start)")
    send_telegram_message("▶️ watcher_loadmedia запущен")

    crash_times = []
    crash_count_today = 0
    last_ok_date: date | None = None
    auto_restart_blocked = False
    bot_proc = None

    while True:
        now = datetime.now()

        if bot_proc is None:
            if not auto_restart_blocked:
                stop_bot_if_any()
                bot_proc = start_bot()
                send_telegram_message("▶️ Бот запущен")
        else:
            rc = bot_proc.poll()
            if rc is not None:
                crash_count_today += 1
                crash_times.append(now)
                window_start = now - timedelta(minutes=RESTART_WINDOW_MINUTES)
                crash_times = [t for t in crash_times if t >= window_start]

                tail = tail_file(BOT_PROC_LOG_FILE, CRASH_TAIL_LINES)
                log(f"Бот упал (код {rc}). Падений в окне: {len(crash_times)} / за сегодня: {crash_count_today}")

                if len(crash_times) > MAX_CRASHES_IN_WINDOW:
                    if not auto_restart_blocked:
                        auto_restart_blocked = True
                        send_telegram_message(
                            ("⚠️ Бот слишком часто падает — авто-рестарт остановлен.\n"
                             f"{len(crash_times)} раз за {RESTART_WINDOW_MINUTES} мин.\n\n"
                             f"Последние строки лога:\n{tail}")[:3800]
                        )
                    bot_proc = None
                else:
                    send_telegram_message(
                        (f"❌ Бот упал (код {rc}). Перезапускаю.\n"
                         f"Крашов сегодня: {crash_count_today}\n\n"
                         f"Последние строки лога:\n{tail}")[:3800]
                    )
                    stop_bot_if_any()
                    bot_proc = start_bot()

        if now.hour >= DAILY_OK_HOUR:
            if last_ok_date is None or last_ok_date != now.date():
                msg = "⚠️ Ежедневный отчёт: авто-рестарт выключен (частые падения)." if auto_restart_blocked else (
                    "✅ Ежедневный отчёт: бот работает, падений за сегодня не было."
                    if crash_count_today == 0
                    else f"⚠️ Ежедневный отчёт: бот жив, но падал {crash_count_today} раз(а)."
                )
                log(msg)
                send_telegram_message(msg)
                last_ok_date = now.date()
                crash_count_today = 0

        time.sleep(CHECK_INTERVAL)


def start_watcher_daemon():
    pid = read_pid(WATCHER_PID_FILE)
    if pid and is_process_alive(pid):
        print(f"watcher_loadmedia уже запущен (pid={pid})")
        return

    python_exe = sys.executable
    script_path = os.path.abspath(__file__)
    cmd = [python_exe, script_path, "run"]

    kwargs = dict(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, cwd=os.getcwd(), env=os.environ.copy())
    if os.name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        kwargs["creationflags"] = CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

    proc = subprocess.Popen(cmd, **kwargs)
    write_pid(WATCHER_PID_FILE, proc.pid)
    print(f"watcher_loadmedia запущен в фоне, pid={proc.pid}")
    log(f"watcher_loadmedia запущен в фоне, pid={proc.pid}")


def stop_watcher():
    load_env()
    stop_bot_if_any()

    pid = read_pid(WATCHER_PID_FILE)
    if pid and is_process_alive(pid):
        log(f"Останавливаю watcher_loadmedia, pid={pid}")
        stop_process(pid)
        time.sleep(1)

    remove_pid(WATCHER_PID_FILE)
    try:
        send_telegram_message("⏹ watcher_loadmedia/бот остановлены вручную (stop)")
    except Exception:
        pass


def print_status():
    wpid = read_pid(WATCHER_PID_FILE)
    bpid = read_pid(BOT_PID_FILE)
    print(f"watcher: pid={wpid}, alive={is_process_alive(wpid) if wpid else False}")
    print(f"bot:     pid={bpid}, alive={is_process_alive(bpid) if bpid else False}")
    if os.path.exists(WATCHER_LOG_FILE):
        print("\nХвост watcher лога:")
        with open(WATCHER_LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            for line in f.readlines()[-20:]:
                print(line.rstrip("\n"))


def print_usage():
    print(
        "Использование:\n"
        "  python watcher_loadmedia.py start\n"
        "  python watcher_loadmedia.py stop\n"
        "  python watcher_loadmedia.py status\n"
        "\n"
        "Для планировщика: python watcher_loadmedia.py start\n"
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print_usage()
        raise SystemExit(0)

    cmd = sys.argv[1].lower()
    if cmd == "start":
        start_watcher_daemon()
    elif cmd == "stop":
        stop_watcher()
    elif cmd == "run":
        watcher_loop()
    elif cmd == "status":
        print_status()
    else:
        print_usage()
