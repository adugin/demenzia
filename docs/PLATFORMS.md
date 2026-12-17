# Общий интерфейс и мобильные адаптеры

По образцу [разделения UI и ядра в AmneziaVPN](https://github.com/amnezia-vpn/amnezia-client/blob/dev/AGENTS.md) общий слой состоит из QML-экранов и версионированного контракта. Сервер, идентификаторы профилей, режимы, маски и GeoSite описаны в [схеме](../contracts/settings-v1.schema.json). Файлы профилей не содержат паролей, сертификатов, приватных ключей, путей systemd или имён сетевых интерфейсов. Настройки устройства хранятся отдельно. Интерфейс получает снимки состояния и список возможностей от платформенного адаптера. QML не разбирает вывод команд, не открывает SSH и не принимает решений о разрешении трафика.

| Платформа | Адаптер и ограничения |
| --- | --- |
| Linux ARM64 | PySide6, локальная служба, разрешение polkit, TUN, nftables и systemd-resolved. Привязки ключей живут за пределами GUI. |
| Android, проектирование | [VpnService](https://developer.android.com/develop/connectivity/vpn) и foreground notification. Защита внешнего сокета через protect, передача TUN-файлового дескриптора нативному транспорту, обработка onRevoke. Для защиты ключей требуется [Keystore](https://developer.android.com/privacy-and-security/keystore). |
| iOS, проектирование | [NEPacketTunnelProvider](https://developer.apple.com/documentation/networkextension/nepackettunnelprovider) в отдельном extension, разрешение Network Extension и передача пакетов через packetFlow. Нужен адаптер между packetFlow и нативным транспортом. [Общий Keychain](https://developer.apple.com/documentation/xcode/configuring-keychain-sharing) связывает приложение и extension. Управление VPN по приложениям ограничено политиками MDM. |

Границей должен оставаться пакетный обмен и контракт данных. Переносить Python-супервизор или команды Linux в мобильное расширение не требуется. Сборка и проверка нативных мобильных адаптеров потребуют соответствующих устройств. Перенос формата настроек не выдаёт право доступа. Устройство должно получить собственные ключи.
