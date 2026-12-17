"""Desktop entry. Opening the window only reads local service state."""
import json
from pathlib import Path
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from client import admin, local_status, provision, remote
from network import lan_config
from profiles import PROFILES

ORDER = tuple(PROFILES)
SETTINGS = Path.home() / ".config" / "demenzia" / "server.json"
INK, MUTED, GREEN, PAPER = "#142c35", "#50656b", "#006751", "#f3f6f6"


def show(preview=False):
    root = tk.Tk()
    root.title("DemenziaVPN")
    root.configure(bg=PAPER)
    root.option_add("*Font", "Sans 11")
    root.resizable(True, False)
    root.minsize(590, 0)
    page = tk.Frame(root, bg=PAPER, padx=28, pady=22)
    page.pack(fill="both", expand=True)
    page.columnconfigure(0, weight=1)
    events = queue.Queue()
    status = tk.StringVar(value="Проверка состояния служб")
    message = tk.StringVar(value="После установки нажмите «Подключить» на вкладке подключения")
    busy = False

    def label(parent, value, size=11, color=INK, bold=False):
        opts = {"textvariable": value} if isinstance(value, tk.StringVar) else {"text": value}
        return tk.Label(parent, **opts, bg=parent["bg"], fg=color,
                        font=("Sans", size, "bold" if bold else "normal"), anchor="w")

    header = tk.Frame(page, bg=PAPER)
    header.grid(row=0, sticky="ew", pady=(0, 14))
    label(header, "DemenziaVPN", 21, bold=True).pack(side="left")
    label(header, status, 10, GREEN, True).pack(side="right")
    tabs = ttk.Notebook(page)
    tabs.grid(row=1, sticky="ew")
    session = tk.Frame(tabs, bg="white", padx=22, pady=18)
    setup = tk.Frame(tabs, bg="white", padx=22, pady=18)
    tabs.add(session, text="   Подключение   ")
    tabs.add(setup, text="   Настройка сервера   ")
    selected = tk.StringVar(value="kuz")
    label(session, "Профиль подключения", 14, bold=True).pack(fill="x")
    for name in ORDER:
        if name in ("kuz", "p1024"):
            label(session, "ГОСТ  ·  TLS 1.2" if name == "kuz" else
                  "Гибридный обмен ключами  ·  TLS 1.3", 10, MUTED).pack(fill="x", pady=(14, 4))
        tk.Radiobutton(session, text=PROFILES[name].title, value=name, variable=selected,
                       bg="white", fg=INK, selectcolor="white", activebackground=PAPER,
                       anchor="w", pady=5).pack(fill="x")
    lan = lan_config()
    mode = f"Вне VPN  ·  {lan}" if lan else "Полный туннель IPv4"
    label(session, mode + "  ·  IPv6 блокируется", 10, MUTED).pack(fill="x", pady=(18, 6))
    label(session, "При обрыве нажмите «Отключить», чтобы вернуть доступ к сети.",
          10, MUTED).pack(fill="x")
    form = tk.Frame(setup, bg="white")
    form.pack(fill="x")
    form.columnconfigure(1, weight=1)
    fields = []
    for i, (title, initial) in enumerate((("IPv4 сервера", ""), ("Пользователь SSH", "root"),
                                           ("Порт SSH", "22"), ("DNS внутри туннеля", "1.1.1.1"),
                                           ("Пароль SSH", ""))):
        label(form, title).grid(row=i, column=0, sticky="w", padx=(0, 18), pady=5)
        field = ttk.Entry(form)
        field.insert(0, initial)
        field.grid(row=i, column=1, sticky="ew")
        fields.append(field)
    fields[-1].configure(show="•")
    saved = False
    if not preview and SETTINGS.is_file():
        try:
            settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
            info = settings["server"]
            current = settings["profiles"]
            if (len(info) == 4 and all(isinstance(s, str) for s in info)
                    and current and set(current) <= PROFILES.keys()):
                for field, value in zip(fields[:4], info):
                    field.delete(0, tk.END)
                    field.insert(0, value)
                selected.set(current[0])
                saved = True
        except (OSError, ValueError, KeyError, TypeError):
            pass
    if saved:
        label(session, "Сервер  ·  " + info[0], 10, GREEN).pack(fill="x", pady=(8, 0))
    label(setup, "Установить на выделенный сервер Ubuntu", 11, bold=True).pack(fill="x", pady=(12, 5))
    choices = {}
    for name in ORDER:
        choices[name] = tk.BooleanVar(value=name in current if saved else name == "kuz")
        tk.Checkbutton(setup, text=PROFILES[name].title, variable=choices[name],
                       bg="white", fg=INK, anchor="w").pack(fill="x")
    label(setup, "Пароль не сохраняется. Для входа по ключу оставьте поле пустым.",
          10, MUTED).pack(fill="x", pady=(8, 0))

    def confirm_key(host, kind, fingerprint):
        result = queue.Queue()
        events.put(("fingerprint", (host, kind, fingerprint, result)))
        return result.get()

    def password():
        value = fields[-1].get()
        fields[-1].delete(0, tk.END)
        return value

    def submit(fn, success):
        nonlocal busy
        if preview or busy:
            return
        busy = True
        for b in buttons:
            b.configure(state="disabled")
        message.set("Выполняется операция…")

        def work():
            try:
                fn()
                events.put(("done", success))
            except subprocess.CalledProcessError as exc:
                cmd = str(exc.cmd[0]).split("/")[-1]
                message = f"Ошибка {cmd} ({exc.returncode}). Проверьте права и журнал служб."
                if cmd == "pkexec" and "connect" in exc.cmd:
                    message += " Если сеть заблокирована, нажмите «Отключить»."
                events.put(("done", message))
            except Exception as exc:
                events.put(("done", str(exc)[:140]))
        threading.Thread(target=work, daemon=True).start()

    def connect():
        name = selected.get()
        if messagebox.askyesno("Включить VPN?", f"{PROFILES[name].title}\n\n"
                               f"{mode}. IPv6 и пересылка трафика контейнеров будут заблокированы. "
                               "Продолжить?", default="no"):
            submit(lambda: admin("connect", name), "Служба подтвердила подключение")

    def install():
        args = [f.get().strip() for f in fields[:4]]
        names = [n for n in ORDER if choices[n].get()]
        if messagebox.askyesno("Установка", f"Установить и запустить VPN на {args[0]}?\n"
                               "На сервере включится пересылка IPv4. Клиент останется отключён.",
                               default="no"):
            secret = password()
            if names:
                selected.set(names[0])
            def setup_gateway():
                provision(*args, names, lambda m: events.put(("update", m)),
                          password=secret, confirm=confirm_key, start=True)
                SETTINGS.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                SETTINGS.write_text(json.dumps({"server": args, "profiles": names}), encoding="utf-8")
                events.put(("installed", args[0]))
            submit(setup_gateway,
                   "Сервер запущен, вход по SSH проверен. Нажмите «Подключить».")

    def server(action):
        host, user, port = [f.get().strip() for f in fields[:3]]
        names = [n for n in ORDER if choices[n].get()]
        verb = "Запустить" if action == "start" else "Остановить"
        if messagebox.askyesno("Службы сервера", f"{verb} выбранные службы VPN на {host}?\n"
                               "Операция меняет пересылку IPv4 на выделенном сервере.",
                               default="no"):
            secret = password()
            submit(lambda: remote(action, host, user, port, names, secret, confirm_key),
                   "Команда выполнена на сервере")

    def button(parent, title, action, secondary=False):
        return tk.Button(parent, text=title, command=action, relief="flat", padx=15,
                         pady=9, bg=PAPER if secondary else GREEN, fg=INK if secondary else "white")

    actions = tk.Frame(session, bg="white")
    actions.pack(fill="x", pady=(22, 0))
    gateway_actions = tk.Frame(setup, bg="white")
    gateway_actions.pack(fill="x", pady=(14, 0))
    buttons = [button(actions, "Подключить", connect),
               button(actions, "Отключить", lambda: submit(lambda: admin("disconnect"),
                      "Блокировка снята"), True),
               button(gateway_actions, "Установить и запустить", install),
               button(gateway_actions, "Запустить службы", lambda: server("start"), True),
               button(gateway_actions, "Остановить", lambda: server("stop"), True)]
    buttons[0].pack(side="left")
    buttons[1].pack(side="left", padx=10)
    for b in buttons[2:]:
        b.pack(side="left", padx=(0, 6))
    footer = label(page, message, 10, MUTED)
    footer.configure(wraplength=545, justify="left")
    footer.grid(row=2, sticky="ew", pady=(14, 0))

    def poll():
        nonlocal busy
        while not events.empty():
            kind, value = events.get()
            if kind == "installed":
                tabs.select(session)
                continue
            if kind == "fingerprint":
                host, algorithm, fingerprint, result = value
                result.put(messagebox.askyesno("Первый вход по SSH",
                    f"{host}  ·  {algorithm}\n{fingerprint}\n\n"
                    "Сверьте отпечаток в консоли провайдера. Доверять этому ключу?",
                    default="no", parent=root))
                continue
            if kind == "status":
                status.set(value)
                root.after(4000, start_refresh)
                continue
            message.set(value)
            if kind == "done":
                busy = False
                for b in buttons:
                    b.configure(state="normal")
        root.after(200, poll)

    def start_refresh():
        def read_status():
            events.put(("status", local_status()))
        threading.Thread(target=read_status, daemon=True).start()

    root.protocol("WM_DELETE_WINDOW", lambda: None if busy else root.destroy())
    poll()
    if preview:
        for b in buttons:
            b.configure(state="disabled")
        status.set("Предпросмотр")
        message.set("Действия с сервером и сетью отключены")
    else:
        start_refresh()
        if not saved:
            tabs.select(setup)
            fields[0].focus_set()
    root.mainloop()
