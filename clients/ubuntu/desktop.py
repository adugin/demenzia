"""Linux adapter for the versioned desktop model. All network jobs are asynchronous."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import threading
import time
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Property, QSettings, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QSystemTrayIcon

import client
import applications
import network
import pairing
import policy
import preferences as prefs
from profiles import PROFILES, public_ip

OPTIONS = dict(light=False, motion=True, notify=True, tray=True, hideIp=True, autoConnect=False, apps=False)
LINKS = {
    "firefox": "https://addons.mozilla.org/addon/ublock-origin/",
    "chrome": "https://chromewebstore.google.com/detail/ublock-origin-lite/ddkjiahejlhfcafbddmgiahcphecmpfh",
    "lists": "https://github.com/AdguardTeam/HostlistsRegistry",
    "geosite": "https://github.com/v2fly/domain-list-community",
}
AUTOSTART = Path.home() / ".config/autostart/DemenziaVPN.desktop"


def protocol(name, node=None):
    p = PROFILES[name]
    if node and node.get("guest"):
        p = p.guest(node["channels"][name])
    title = p.title.split(" · ")[0]
    hint = (
        "ГОСТ 2012-512  ·  TLS 1.2"
        if p.group == "-"
        else "Гибридный  ·  TLS 1.3"
        if name == "p1024"
        else "Экспериментальный  ·  TLS 1.3"
    )
    return dict(id=name, title=title, hint=hint, port=p.port, cipher=p.suite)


def amount(count: int) -> str:
    value = float(count)
    label = "Б"
    for unit in ("КБ", "МБ", "ГБ", "ТБ"):
        if value < 1024:
            break
        value /= 1024
        label = unit
    return (f"{value:.1f}" if 0 < value < 10 else f"{value:.0f}") + " " + label


def read_status():
    text = client.local_status()
    lock = network.Firewall(network.GUARD).marker.exists()
    name = text.partition(" · ")[2] if text.startswith("Подключено") else ""
    state = (
        "on"
        if name in PROFILES
        else "starting"
        if text.startswith("Подключение")
        else "stopping"
        if text.startswith("Отключение")
        else "locked"
        if lock
        else "unknown"
        if text in ("Статус неизвестен", "Защита не подтверждена")
        else "error"
        if "Сбой" in text
        else "off"
    )
    stats = dict(time="00:00", rx="0 Б", tx="0 Б")
    if state == "on":
        try:
            for side in ("rx", "tx"):
                f = Path("/sys/class/net", network.IFACE, "statistics", side + "_bytes")
                stats[side] = amount(int(f.read_text()))
            since = network.run(
                "systemctl",
                "show",
                f"demenzia-client@{name}.service",
                "-p",
                "ActiveEnterTimestampMonotonic",
                "--value",
            ).stdout
            elapsed = max(0, int(time.monotonic() - int(since) / 1e6))
            stats["time"] = f"{elapsed // 3600:02d}:{elapsed // 60 % 60:02d}:{elapsed % 60:02d}"
        except (ValueError, OSError, subprocess.SubprocessError):
            state = "unknown"
    app_routing = state == "on" and applications.active(name)
    return dict(state=state, locked=lock, protocol=name, appRouting=app_routing, **stats)


def user_error(exc):
    if isinstance(exc, subprocess.CalledProcessError):
        if str(exc.cmd[0]).endswith("pkexec"):
            if exc.returncode in (126, 127):
                return "Системное подтверждение отменено или недоступно"
            return "Служба не завершила операцию. Проверьте диагностику и состояние блокировки"
        return "Команда не выполнена. Проверьте доступ SSH, права и состояние сервера"
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "Время ожидания истекло. Проверьте подключение и повторите попытку"
    if isinstance(exc, (ValueError, RuntimeError, PermissionError)):
        return str(exc)[:220]
    if isinstance(exc, OSError):
        return "Операция недоступна. Проверьте доступ к сети или выбранному файлу"
    return "Не удалось завершить операцию. Проверьте данные и состояние служб"


def file_path(url):
    value = QUrl(url)
    if not value.isLocalFile() or value.host() or not Path(value.toLocalFile()).is_absolute():
        raise ValueError("Выберите локальный файл")
    return Path(value.toLocalFile())


class Desktop(QObject):
    changed = Signal()
    liveChanged = Signal()
    filterUpdated = Signal()
    message = Signal(str, bool)
    navigate = Signal(str)
    trustRequired = Signal(str, str, str)
    _status = Signal(object)
    _result = Signal(object)
    _progress = Signal(str)

    def __init__(self, bundle, preview=False, settings=None):
        super().__init__()
        self.bundle = bundle
        self.preview = preview
        self.data = prefs.validate(settings) if settings is not None else prefs.load()
        self.config = QSettings()
        self.opts = {k: self.config.value(k, v, type=bool) if not preview else v for k, v in OPTIONS.items()}
        self.opts["startup"] = AUTOSTART.is_file()
        self.tray = not preview and QSystemTrayIcon.isSystemTrayAvailable()
        self._catalog = policy.catalog(bundle / "geosite.json.gz")
        self._snapshot = dict(state="unknown", locked=False, protocol="", time="00:00", rx="", tx="")
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="demenzia")
        self._reading = self._closing = False
        self._generation = 0
        self._job = self._note = ""
        self._trusted = False
        self._confirm = threading.Event()
        self._shield = {}
        self._server = {}
        self._domain = {}
        self._access = {}
        self._programs = []
        saved = [] if preview else self.config.value("favorites", [], type=list)
        self._favorites = [k for k in saved if isinstance(k, str)] if isinstance(saved, list) else []
        self._sockets = -1
        self._packet = self._transfer = {}
        self._secret = None
        self._diagnostic = ""
        self._egress = {}
        self._events = []
        self._status.connect(self._accept_status)
        self._result.connect(self._finish)
        self._progress.connect(self._set_note)
        self._expiry = QTimer(self, singleShot=True, interval=180000)
        self._expiry.timeout.connect(self.clearSession)
        self._timer = QTimer(self, interval=1100)
        self._timer.timeout.connect(self.poll)
        self._timer.start()
        self.poll()

    @property
    def busy(self):
        return bool(self._job)

    @property
    def info(self):
        node = prefs.current(self.data)
        names = node.get("profiles", [])
        servers = [
            {
                **s,
                "display": ("Гостевой доступ" if s.get("guest") else "Собственный VPS")
                if self.opts["hideIp"]
                else s["host"],
            }
            for s in self.data["servers"]
        ]
        return dict(
            preview=self.preview,
            node=node,
            servers=servers,
            protocol=protocol(node["protocol"], node) if node else {},
            protocols=[protocol(name, node) for name in names],
            available=[protocol(name) for name in PROFILES],
            lan=network.lan_config(),
            routing=self.data["routing"],
            prefs=self.opts,
            geoVersion=self._catalog["version"],
            shield=self._shield,
            domain=self._domain,
            serverStatus=self._server,
            access=self._access,
            transfer=self._transfer,
            programs=self._programs,
            favorites=self._favorites,
            sockets=self._sockets,
            session=self._secret is not None,
            diagnostic=self._diagnostic,
            egress=self._egress,
            capabilities=dict(
                tray=self.tray,
                startup=True,
                linux=True,
                manage=bool(node and not node.get("guest")),
                guest=True,
                apps=True,
                proxy=False,
            ),
        )

    @property
    def groups(self):
        return sorted(self._catalog["groups"])

    @property
    def live(self):
        view = self._snapshot.copy()
        state = {"connect": "starting", "disconnect": "stopping"}.get(self._job, str(view["state"]))
        view.update(
            state=state,
            connected=state == "on",
            pending=state in ("starting", "stopping"),
            stopping=state == "stopping",
            busy=self.busy,
            job=self._job,
            note=self._note,
            text={
                "off": "VPN отключён",
                "on": "VPN подключён",
                "unknown": "Проверка службы",
                "locked": "Сеть заблокирована",
                "starting": "Подключение…",
                "stopping": "Отключение…",
                "error": "Ошибка подключения",
            }[state],
        )
        return view

    # Preserve the getter types for Python and expose Qt's named metatypes to QML.
    if not TYPE_CHECKING:
        info = Property("QVariantMap", info.fget, notify=changed)
        groups = Property("QStringList", groups.fget, constant=True)
        live = Property("QVariantMap", live.fget, notify=liveChanged)

    @Slot()
    def stop(self):
        self._closing = True
        self._timer.stop()
        self._trusted = False
        self._confirm.set()
        self._secret = None
        self._pool.shutdown(wait=False, cancel_futures=True)

    @Slot(result=bool)
    def hideOnClose(self):
        if self.busy:
            self.message.emit("Дождитесь завершения операции", False)
            return True
        return self.tray and self.opts["tray"] and QSystemTrayIcon.isSystemTrayAvailable()

    @Slot()
    def clearSession(self):
        self._secret = None
        self._expiry.stop()
        self.changed.emit()

    def poll(self):
        if self._closing or self._reading or self._job in ("connect", "disconnect"):
            return
        self._reading = True
        generation = self._generation

        def read():
            try:
                snapshot = read_status()
            except Exception:
                snapshot = dict(self._snapshot, state="unknown")
            if not self._closing:
                self._status.emit((generation, snapshot))

        self._pool.submit(read)

    @Slot(object)
    def _accept_status(self, result):
        self._reading = False
        generation, snapshot = result
        if generation == self._generation:
            self._update(snapshot)

    def _update(self, snapshot):
        if self._snapshot != snapshot:
            if self._sockets >= 0 and not snapshot.get("appRouting"):
                self._sockets = -1
                self.changed.emit()
            if self._snapshot["state"] != snapshot["state"]:
                self.clearEgress()
                self._events = (self._events + [time.strftime("%H:%M:%S") + "  " + snapshot["state"]])[-30:]
            self._snapshot = snapshot
            self.liveChanged.emit()

    @Slot(str)
    def _set_note(self, text):
        self._note = text
        self.liveChanged.emit()

    def submit(self, job, label, task, done):
        self._job = job
        self._set_note(label)

        def work():
            try:
                result, problem = task(), ""
            except Exception as exc:
                result, problem = None, user_error(exc)
            if not self._closing:
                self._result.emit((done, result, problem))

        self._pool.submit(work)

    @Slot(object)
    def _finish(self, outcome):
        done, result, problem = outcome
        job, self._job = self._job, ""
        self._note = ""
        if problem:
            self.message.emit(problem, True)
            if job in ("shield", "remote", "provision", "devices"):
                self.clearSession()
        else:
            try:
                done(result)
            except Exception as exc:
                self.message.emit(user_error(exc), True)
        self.liveChanged.emit()
        self.changed.emit()
        if not problem and job == "shield" and result and "sources" in result:
            self.filterUpdated.emit()
        self.poll()

    def confirm(self, host, kind, fp):
        self._trusted = False
        self._confirm.clear()
        if self._closing:
            return False
        self.trustRequired.emit(host, kind, fp)
        return self._confirm.wait(180) and self._trusted

    @Slot(bool)
    def trust(self, answer):
        self._trusted = answer
        self._confirm.set()

    def save(self, data):
        data = prefs.validate(data)
        if not self.preview:
            prefs.save(data)
        if data["current"] != self.data["current"] or prefs.current(data).get("guest") != prefs.current(
            self.data
        ).get("guest"):
            self._shield = self._server = self._domain = self._access = {}
            self._packet = self._transfer = {}
            self.clearSession()
        self._egress = {}
        self.data = data
        self.changed.emit()

    @Slot()
    def autostart(self):
        if self.live["state"] == "off" and prefs.current(self.data):
            self.run("toggle", {})

    def toggle(self, node, exit_after=False):
        if self.live["pending"] or (self.live["state"] == "unknown" and not self.live["locked"]):
            raise ValueError("Дождитесь проверки службы")
        if self.live["locked"] or self.live["connected"]:
            action, label, args, data = "disconnect", "Отключаю VPN", (), None
        elif exit_after:
            raise ValueError("Состояние VPN изменилось. Проверьте подключение")
        else:
            if not node:
                return self.navigate.emit("Setup")
            action, label, args = "connect", "Подтвердите подключение", (node["protocol"], "--options")
            data = dict(host=node["host"], dns=node["dns"], policy=self.data["routing"])
            if self.opts["apps"]:
                data["apps"] = True

        def change():
            if data and data.get("apps"):
                applications.prepare()
            client.admin(action, *args, data=data)
            return read_status()

        self._generation += 1

        def changed(snapshot):
            self._update(snapshot)
            if exit_after and snapshot["state"] == "off" and not snapshot["locked"]:
                self.navigate.emit("Exit")

        self.submit(action, label, change, changed)

    @Slot("QVariantMap", result=bool)
    def saveRoutes(self, options):
        try:
            if self.busy or self.live["locked"] or self.live["connected"]:
                raise ValueError("Сначала отключите VPN на главном экране")
            selection = policy.validate(options)
            policy.Matcher(policy.split(selection)[1], self._catalog["groups"])
            self.save({**self.data, "routing": selection})
            self.message.emit("Маршруты сохранены для следующего подключения", False)
            return True
        except Exception as exc:
            self.message.emit(user_error(exc), True)
            return False

    @Slot(str, "QVariantMap")
    def run(self, action, options):
        try:
            if self.busy:
                raise ValueError("Дождитесь завершения текущей операции")
            if self.preview and action not in {
                "protocol",
                "server",
                "setting",
                "routing",
                "importRules",
                "edit",
                "programs",
                "favorite",
            }:
                raise ValueError("В режиме просмотра службы и файлы не изменяются")
            if self.live["locked"] and action in {
                "protocol",
                "server",
                "provision",
                "remote",
                "edit",
                "forget",
                "routing",
                "restore",
                "shield",
                "devices",
                "pair",
                "accept",
            }:
                raise ValueError("Сначала отключите VPN на главном экране")
            self._run(action, options, prefs.current(self.data))
        except Exception as exc:
            self.message.emit(user_error(exc), True)

    def _run(self, action, options, node):
        if action in ("toggle", "disconnectExit"):
            return self.toggle(node, exit_after=action == "disconnectExit")
        if action == "protocol":
            self.save(prefs.upsert(self.data, {**node, "protocol": options["id"]}))
        elif action == "server":
            self.save({**self.data, "current": options["id"]})
        elif action == "setting":
            name = options["name"]
            if name == "apps" and (self.live["locked"] or self.live["connected"]):
                raise ValueError("Отключите VPN для изменения маршрута приложений")
            if name not in self.opts or type(options["value"]) is not bool:
                raise ValueError("Неверная настройка")
            value = options["value"]
            if name == "startup" and not self.preview:
                if value:
                    prefs.write(
                        AUTOSTART,
                        (
                            b"[Desktop Entry]\nType=Application\nName=DemenziaVPN\n"
                            b"Exec=/usr/local/bin/demenzia --autostart\nTerminal=false\n"
                        ),
                    )
                else:
                    AUTOSTART.unlink(missing_ok=True)
            elif not self.preview:
                self.config.setValue(name, value)
            self.opts[name] = value
            self.changed.emit()
        elif action in ("programs", "favorite", "launch", "sockets"):
            self.application(action, options)
        elif action == "edit":
            updated = {**node, "name": options["name"].strip()}
            if not node.get("guest"):
                updated.update(
                    dns=public_ip(options["dns"].strip()),
                    user=options["user"].strip(),
                    port=int(options["port"]),
                )
            self.save(prefs.upsert(self.data, updated))
            self.clearSession()
            self.message.emit("Настройки сервера сохранены", False)
            self.navigate.emit("Back")
        elif action == "forget":
            remaining = [row for row in self.data["servers"] if row["host"] != node["host"]]
            self.save(
                {**self.data, "servers": remaining, "current": remaining[0]["host"] if remaining else ""}
            )
            self.navigate.emit("Home")
            self.message.emit("Запись удалена с устройства. Службы VPS и ключи сохранены", False)
        elif action == "routing":
            self.saveRoutes(options)
        elif action == "exportRules":
            selection = policy.validate(options["routing"])
            prefs.write(
                file_path(options["url"]), json.dumps(selection, ensure_ascii=False, indent=2).encode()
            )
            self.message.emit("Правила сохранены в JSON", False)
        elif action == "exportCode":
            from share import as_png, encode_routes

            prefs.write(file_path(options["url"]), as_png(encode_routes(self.data["routing"]["rules"])))
            self.message.emit("QR-код сохранён", False)
        elif action in ("backup", "restore"):
            path = file_path(options["url"])
            secret = options["password"]
            if action == "backup":
                self.submit(
                    "backup",
                    "Шифрование настроек",
                    lambda: prefs.write(path, prefs.protect(self.data, secret)),
                    lambda _: self.message.emit("Зашифрованная копия сохранена", False),
                )
            else:

                def restored(data):
                    policy.Matcher(policy.split(data["routing"])[1], self._catalog["groups"])
                    self.save(data)
                    self.navigate.emit("Home")
                    self.message.emit(
                        "Настройки восстановлены. Для новых устройств нужен доступ к серверу", False
                    )

                self.submit(
                    "restore",
                    "Проверка резервной копии",
                    lambda: prefs.unprotect(prefs.read_limited(path), secret),
                    restored,
                )
        elif action == "provision":
            return self.provision(options)
        elif action in ("pair", "accept", "importAccess", "exportAccess", "copyAccess"):
            return self.access(action, options)
        elif action in ("remote", "shield", "devices"):
            return self.remote(action, options, node)
        elif action == "link":
            if not QDesktopServices.openUrl(QUrl(LINKS[options["id"]])):
                raise RuntimeError("Не удалось открыть браузер")
        elif action == "diagnose":
            self.submit(
                action, "Проверка служб", self.diagnose, lambda text: setattr(self, "_diagnostic", text)
            )
        elif action == "egress":
            self.clearEgress()
            if self.live["state"] not in ("off", "on"):
                raise ValueError("Дождитесь готовности сети")
            state = self.live["state"]
            profile = self.live["protocol"]

            def checked(address):
                if (state, profile) != (self.live["state"], self.live["protocol"]):
                    raise ValueError("Состояние изменилось. Повторите проверку")
                self._egress = dict(
                    address=address,
                    time=time.strftime("%H:%M:%S"),
                    matches=address == node.get("host"),
                    connected=state == "on",
                )

            self.submit(action, "Проверяю выход через api.ipify.org", client.check_egress, checked)
        else:
            raise ValueError("Действие недоступно")

    @Slot()
    def clearEgress(self):
        if self._egress:
            self._egress = {}
            self.changed.emit()

    @Slot()
    def clearTransfer(self):
        self._packet = self._transfer = {}
        self.changed.emit()

    def application(self, action, options):
        if action == "programs":
            if not self.preview:
                self.submit(
                    action,
                    "Читаю список приложений",
                    applications.catalog,
                    lambda items: setattr(self, "_programs", items),
                )
            return
        if action == "sockets":
            if not self.live.get("appRouting"):
                raise ValueError("Исключения не активны в этом сеансе")
            self.submit(
                action,
                "Проверяю сокеты",
                applications.count_sockets,
                lambda count: setattr(self, "_sockets", count),
            )
            return
        key = options["id"]
        if not any(p["id"] == key and not p["reason"] for p in self._programs):
            raise ValueError("Выберите поддерживаемое приложение")
        if action == "favorite":
            if key in self._favorites:
                self._favorites.remove(key)
            else:
                self._favorites.append(key)
            if not self.preview:
                self.config.setValue("favorites", self._favorites)
            self.changed.emit()
            return
        if not self.live.get("appRouting") or not self.live["connected"]:
            raise ValueError("Сначала включите исключения и подключите VPN")
        profile = self.live["protocol"]
        self._sockets = -1
        self.submit(
            action,
            "Запускаю в отдельной группе",
            lambda: applications.launch(key, profile),
            lambda _: self.message.emit("Запрос на запуск передан. Проверьте соединения группы", False),
        )

    def transfer(self, packet, outgoing):
        from share import image_url

        raw = pairing.encode(packet)
        details = dict(
            outgoing=outgoing,
            kind=packet["kind"],
            title=protocol(packet["profile"])["title"],
            fingerprint=pairing.fingerprint(packet),
            code=image_url(raw) if outgoing else "",
        )
        if packet["kind"] == "grant":
            previous = next((s for s in self.data["servers"] if s["host"] == packet["host"]), {})
            details.update(
                host=packet["host"],
                port=46400 + packet["channel"],
                replaces=packet["profile"] in previous.get("channels", {}),
            )
        self._packet, self._transfer = packet, details
        self.changed.emit()

    def access(self, action, options):
        import share

        if action == "pair":
            name = options["profile"]
            if name not in PROFILES:
                raise ValueError("Выберите протокол")
            self.submit(
                "pair",
                "Готовлю ключ на устройстве",
                lambda: client.admin("pair", data={"profile": name}),
                lambda packet: self.transfer(pairing.validate(packet, "request"), True),
            )
        elif action == "importAccess":
            self.clearTransfer()
            if options.get("url"):
                path = file_path(options["url"])
                raw = (
                    pairing.PREFIX + share.read_png(path, pairing.PREFIX)
                    if path.suffix.lower() in (".png", ".jpg", ".jpeg")
                    else prefs.read_limited(path, pairing.LIMIT)
                )
            else:
                text = QGuiApplication.clipboard().text().strip()
                if len(text) > pairing.LIMIT:
                    raise ValueError("Слишком большой код доступа")
                raw = text.encode("utf-8")
            packet = pairing.decode(raw)
            if packet["kind"] != options["kind"]:
                raise ValueError(
                    "Нужен запрос устройства"
                    if options["kind"] == "request"
                    else "Нужен ответ владельца сервера"
                )
            if packet["kind"] == "request" and packet["profile"] not in prefs.current(self.data).get(
                "profiles", []
            ):
                raise ValueError("Добавьте запрошенный протокол на VPS")
            self.transfer(packet, False)
        elif action == "accept":
            if self._transfer.get("outgoing", True) or not options.get("verified"):
                raise ValueError("Сначала сверьте отпечаток")
            grant = pairing.validate(self._packet, "grant")
            updated = prefs.as_guest(self.data, grant, options["name"])

            def accepted(_):
                self.save(updated)
                self.clearTransfer()
                self.navigate.emit("Home")
                self.message.emit("Гостевой профиль добавлен. Теперь можно подключиться", False)

            self.submit(
                "accept", "Закрепляю сертификат сервера", lambda: client.admin("accept", data=grant), accepted
            )
        else:
            if not self._transfer.get("outgoing"):
                raise ValueError("Сначала создайте код")
            raw = pairing.encode(self._packet)
            if action == "copyAccess":
                QGuiApplication.clipboard().setText(raw.decode("ascii"))
                self.message.emit("Публичный код скопирован", False)
            else:
                path = file_path(options["url"])
                prefs.write(path, share.as_png(raw) if path.suffix.lower() == ".png" else raw)
                self.message.emit("Код сохранён", False)

    @Slot(result=str)
    def routeCode(self):
        from share import image_url, encode_routes

        try:
            return image_url(encode_routes(self.data["routing"]["rules"]))
        except Exception as exc:
            self.message.emit(user_error(exc), True)
            return ""

    @Slot(str, result="QVariantList")
    def importRules(self, url):
        try:
            path = file_path(url)
            if path.suffix.lower() in (".jpg", ".png", ".jpeg"):
                from share import read_routes

                return read_routes(path)
            return policy.parse_list(prefs.read_limited(path, 1048576).decode("utf-8-sig"))
        except Exception as exc:
            self.message.emit(user_error(exc), True)
            return []

    @Slot(str, result="QVariantList")
    def parseRules(self, text):
        try:
            return policy.parse_list(text)
        except Exception as exc:
            self.message.emit(user_error(exc), True)
            return []

    @Slot(str, "QVariantMap", result=str)
    def routeFor(self, text, routing):
        try:
            decision = policy.explain(routing, text, network.lan_config(), self._catalog["groups"])
            detail = decision["rule"] or "основной маршрут"
            return ("Через VPN" if decision["vpn"] else "Напрямую") + "  ·  " + detail
        except Exception as exc:
            return user_error(exc)

    def provision(self, options):
        host, user = public_ip(options["host"].strip()), options["user"].strip()
        port = int(options["port"])
        names = options["profiles"]
        client.gateway(host, user, port, names)
        previous = next((n for n in self.data["servers"] if n["host"] == host), {})
        if previous.get("guest"):
            raise ValueError("Уже есть гостевой профиль этого сервера")
        all_names = [n for n in PROFILES if n in names or n in previous.get("profiles", [])]
        proposed = dict(
            host=host,
            user=user,
            port=port,
            dns=public_ip(options["dns"].strip()),
            profiles=all_names,
            protocol=previous.get("protocol", names[0]),
            name=options["name"].strip() or "Личный сервер",
        )
        updated = prefs.upsert(self.data, proposed)

        def install():
            client.provision(
                host,
                user,
                port,
                proposed["dns"],
                names,
                progress=self._progress.emit,
                password=options["password"],
                confirm=self.confirm,
                start=True,
                shield=options["shield"],
            )
            return updated

        def installed(result):
            self.save(result)
            self.navigate.emit("Home")
            self.message.emit("Сервер настроен, вход по SSH проверен", False)

        self.submit("provision", "Проверка доступа к серверу", install, installed)

    def remote(self, action, options, node):
        if not node:
            raise ValueError("Сначала добавьте свой сервер")
        if node.get("guest"):
            raise ValueError("Действие доступно только владельцу VPS")
        names = options.get("profiles") or node["profiles"]
        args = node["host"], node["user"], node["port"], names
        password = options.get("password", "") or self._secret or ""
        kwargs = {"password": password, "confirm": self.confirm}
        request = options["request"]
        operation = request["action"]
        if action == "devices" and operation == "issue":
            if self._transfer.get("outgoing", True) or not request.get("verified"):
                raise ValueError("Сверьте отпечаток с получателем")
            request = {**request, "request": pairing.validate(self._packet, "request")}

        def execute():
            if action == "devices":
                return client.device_request(*args, request, node["dns"], **kwargs)
            if action == "shield":
                return client.shield_request(*args, request, **kwargs)
            if operation not in ("start", "stop", "restart", "status", "install-shield", "upgrade"):
                raise ValueError("Неверное действие с сервером")
            result = client.remote(operation, *args, **kwargs)
            return result or client.remote("status", *args, **kwargs)

        def completed(data):
            if password and options.get("remember", False):
                self._secret = password
                self._expiry.start()
            if action == "remote":
                self._server = data
            elif action == "devices":
                self._access = {
                    "devices": [dict(row, title=protocol(row["profile"])["title"]) for row in data["devices"]]
                }
                if data.get("grant"):
                    self.transfer(data["grant"], True)
                elif operation != "list":
                    self.clearTransfer()
            elif operation == "check":
                self._domain = data
            else:
                self._shield = data
                self._domain = {}
            if operation not in ("status", "check", "list", "code"):
                self.message.emit("Изменения на сервере подтверждены", False)

        self.submit(action, "Выполняю запрос по SSH", execute, completed)

    def diagnose(self):
        rows = []
        for title, args in [
            ("Системный DNS", ("systemctl", "is-active", "systemd-resolved.service")),
            ("Туннель", ("ip", "-brief", "link", "show", "dev", network.IFACE)),
        ]:
            result = network.run(*args, check=False)
            rows.append(title + "  ·  " + ("активен" if not result.returncode else "неактивен"))
        lan = network.direct_lan(network.lan_config())
        if lan:
            rows.append(f"Исключение  ·  {lan[0]} через {lan[1]}")
        rows.append("GeoSite  ·  " + self._catalog["version"])
        for name, p in PROFILES.items():
            state = network.run(
                "systemctl", "is-active", f"demenzia-client@{name}.service", check=False
            ).stdout.strip()
            rows.append(p.title.split(" · ")[0] + "  ·  " + state)
        return "\n".join(rows + [""] + self._events)
