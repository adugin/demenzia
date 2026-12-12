"""Desktop entry. Opening the window only reads local service state."""
import queue
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from client import admin, provision, remote
from profiles import PROFILES

ORDER = ("kuz", "magma", "x768", "p768", "p1024")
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
    message = tk.StringVar(value="Установка не включает VPN")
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
        if name in ("kuz", "x768"):
            label(session, "ГОСТ  ·  TLS 1.2" if name == "kuz" else
                  "Гибридный обмен ключами  ·  TLS 1.3", 10, MUTED).pack(fill="x", pady=(14, 4))
        tk.Radiobutton(session, text=PROFILES[name].title, value=name, variable=selected,
                       bg="white", fg=INK, selectcolor="white", activebackground=PAPER,
                       anchor="w", pady=5).pack(fill="x")
    label(session, "Полный туннель IPv4  ·  IPv6 блокируется", 10, MUTED).pack(fill="x", pady=(18, 6))
    label(session, "При обрыве нажмите «Отключить», чтобы вернуть доступ к сети.",
          10, MUTED).pack(fill="x")
    form = tk.Frame(setup, bg="white")
    form.pack(fill="x")
    form.columnconfigure(1, weight=1)
    fields = []
    for i, (title, initial) in enumerate((("IPv4 сервера", ""), ("Пользователь SSH", ""),
                                           ("Порт SSH", "22"), ("DNS внутри туннеля", ""))):
        label(form, title).grid(row=i, column=0, sticky="w", padx=(0, 18), pady=5)
        field = ttk.Entry(form)
        field.insert(0, initial)
        field.grid(row=i, column=1, sticky="ew")
        fields.append(field)
    label(setup, "Установить на выделенный сервер Ubuntu", 11, bold=True).pack(fill="x", pady=(12, 5))
    choices = {}
    for name in ORDER:
        choices[name] = tk.BooleanVar(value=name == "kuz")
        tk.Checkbutton(setup, text=PROFILES[name].title, variable=choices[name],
                       bg="white", fg=INK, anchor="w").pack(fill="x")
    label(setup, "Нужны проверенный ключ хоста, SSH-ключ и права root или sudo -n.",
          10, MUTED).pack(fill="x", pady=(8, 0))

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
                events.put(("done", f"Ошибка {cmd} ({exc.returncode}). Проверьте права и журнал служб."))
            except Exception as exc:
                events.put(("done", str(exc)[:140]))
        threading.Thread(target=work, daemon=True).start()

    def connect():
        name = selected.get()
        if messagebox.askyesno("Включить VPN?", f"{PROFILES[name].title}\n\n"
                               "Это переключит маршруты всей машины и заблокирует внешний "
                               "трафик других приложений и контейнеров. Продолжить?", default="no"):
            submit(lambda: admin("connect", name), "Служба подтвердила подключение")

    def install():
        args = [f.get().strip() for f in fields]
        names = [n for n in ORDER if choices[n].get()]
        if messagebox.askyesno("Установка", f"Установить пакеты и службы на {args[0]}?\n"
                               "VPN останется выключенным.", default="no"):
            submit(lambda: provision(*args, names, lambda m: events.put(("update", m))),
                   "Профили установлены. Серверные службы остановлены")

    def server(action):
        host, user, port = [f.get().strip() for f in fields[:3]]
        names = [n for n in ORDER if choices[n].get()]
        verb = "Запустить" if action == "start" else "Остановить"
        if messagebox.askyesno("Службы сервера", f"{verb} выбранные службы VPN на {host}?\n"
                               "Операция меняет пересылку IPv4 на выделенном сервере.",
                               default="no"):
            submit(lambda: remote(action, host, user, port, names),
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
               button(gateway_actions, "Установить", install),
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
            message.set(value)
            if kind == "done":
                busy = False
                for b in buttons:
                    b.configure(state="normal")
        root.after(200, poll)

    def refresh():
        try:
            states = subprocess.run(["systemctl", "is-active",
                                     *[f"demenzia-client@{n}.service" for n in ORDER]],
                                    text=True, capture_output=True, timeout=2).stdout.splitlines()
            if len(states) != len(ORDER):
                status.set("Статус неизвестен")
            elif "active" in states:
                status.set("Подключено · " + ORDER[states.index("active")])
            elif "failed" in states:
                status.set("Сбой · проверьте блокировку")
            elif "activating" in states:
                status.set("Подключение…")
            else:
                status.set("Нет подключения")
        except (OSError, subprocess.TimeoutExpired):
            status.set("Статус неизвестен")
        root.after(4000, refresh)

    root.protocol("WM_DELETE_WINDOW", lambda: None if busy else root.destroy())
    poll()
    if preview:
        for b in buttons:
            b.configure(state="disabled")
        status.set("Предпросмотр")
        message.set("Действия с сервером и сетью отключены")
    else:
        refresh()
    root.mainloop()
