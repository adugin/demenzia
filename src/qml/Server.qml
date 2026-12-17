import QtQuick
import QtQuick.Layouts

ScreenPage {
    id: root
    property var node: vpn.info.node
    property var services: vpn.info.serverStatus.services || ({})
    property bool edit: false
    property bool reveal: false
    readonly property bool available: !vpn.live.locked && !vpn.live.busy
    readonly property bool owner: vpn.info.capabilities.manage
    title: "Сервер"
    Card {
        RowItem {
            text: root.node.name || ""; hint: root.reveal || !vpn.info.prefs.hideIp ? (root.node.host || "") : "Адрес скрыт"
            glyph: "server"; iconColor: Theme.accent; tile: true
            trailing: root.reveal ? "eye-off" : "eye"
            onClicked: root.reveal = !root.reveal
        }
        Divider { inset: 70 }
        RowItem { text: "Изменить параметры"; glyph: "pencil"; trailing: root.edit ? "x" : "chevron-down"; onClicked: root.edit = !root.edit }
    }
    ColumnLayout {
        visible: root.edit; Layout.fillWidth: true; spacing: 9
        Section { text: root.owner ? "Название, пользователь, порт SSH и DNS" : "Название" }
        Field { id: label; text: root.node.name || ""; placeholderText: "Название"; maximumLength: 64 }
        RowLayout {
            visible: root.owner
            Layout.fillWidth: true
            Field { id: login; text: root.node.user || ""; placeholderText: "Логин SSH"; maximumLength: 31 }
            Field { id: port; text: root.node.port || "22"; placeholderText: "Порт"; Layout.maximumWidth: 94; validator: IntValidator {bottom: 1; top: 65535} }
        }
        Field { id: dns; visible: root.owner; text: root.node.dns || ""; placeholderText: "DNS в туннеле" }
        Txt { visible: root.owner; Layout.fillWidth: true; color: Theme.muted; size: 13; text: "Если на VPS работает AdGuard Home, запросы DNS направляются в него. Для смены адреса VPS добавьте новый сервер." }
        UiButton { text: "Сохранить"; Layout.fillWidth: true; enabled: root.available; onClicked: vpn.run("edit",{name:label.text,user:login.text,port:port.text,dns:dns.text}) }
    }
    RowItem { visible: root.owner; text: "Устройства и доступ"; glyph: "laptop"; onClicked: Nav.push("Devices") }
    Section { text: root.owner ? "Управление через SSH" : "Гостевой доступ" }
    Txt { visible: !root.owner; Layout.fillWidth: true; size: 14; color: Theme.muted; text: "Доступ к VPN выдал владелец сервера. Только он может управлять службами и настройками фильтрации." }
    Auth { id: auth; visible: root.owner }
    UiButton { visible: root.owner; text: "Проверить сервер"; enabled: root.available; glyph: "refresh-cw"; Layout.fillWidth: true; onClicked: auth.execute({action:"status"}) }
    Txt {
        visible: !!vpn.info.serverStatus.os; color: Theme.good; Layout.fillWidth: true; size: 14
        text: "Ubuntu " + (vpn.info.serverStatus.version || "") + "  ·  SSH доступен"
    }
    Card {
        visible: root.owner && !!vpn.info.serverStatus.installed && !vpn.info.serverStatus.devices
        pad: 16; gap: 10
        Txt { text: "Доступно обновление"; Layout.fillWidth: true; weight: Font.DemiBold }
        Txt { text: "Добавляет гостевые устройства. Обновите в период простоя. Ключи и настройки DNS сохранятся."; size: 14; color: Theme.muted; Layout.fillWidth: true }
        UiButton {
            text: "Обновить компоненты"; Layout.fillWidth: true; enabled: root.available
            onClicked: {
                root.target = ""; root.operation = "upgrade"
                root.confirmText = "Обновить службы VPN на VPS? Они ненадолго остановятся. Потребуется проверка нового входа по SSH."
            }
        }
    }
    Card {
        Repeater {
            model: vpn.info.protocols
            RowItem {
                required property var modelData
                property var service: root.services[modelData.id]
                glyph: "key-round"; text: modelData.title; iconColor: service && service.active ? Theme.good : Theme.muted
                hint: "TCP " + modelData.port + (service ? service.active ? "  ·  Запущен" : "  ·  Остановлен" : "")
                trailing: !root.owner ? "" : service && service.active ? "unplug" : "power"
                enabled: root.owner && root.available
                onClicked: {
                    root.target = modelData.id
                    root.operation = service && service.active ? "stop" : "start"
                    root.confirmText = (root.operation === "stop" ? "Остановить " : "Запустить ") + modelData.title + " на VPS?"
                }
            }
        }
    }
    property string target
    property string operation
    property string confirmText
    Card {
        visible: !!root.confirmText; pad: 16; gap: 10
        Txt { text: root.confirmText; weight: Font.Medium; Layout.fillWidth: true }
        Txt { text: "Остановка прервёт подключение этого профиля."; visible: root.operation === "stop"; color: Theme.muted; size: 13; Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            UiButton { text: "Отмена"; kind: "secondary"; Layout.fillWidth: true; onClicked: root.confirmText = "" }
            UiButton { text: "Подтвердить"; enabled: root.available; Layout.fillWidth: true; onClicked: { auth.execute({action:root.operation}, root.target ? [root.target] : []); root.confirmText = "" } }
        }
    }
    UiButton { objectName: "addProtocols"; text: "Добавить протоколы"; visible: root.owner && vpn.info.protocols.length < 4; enabled: root.available; glyph: "plus"; kind: "secondary"; Layout.fillWidth: true; onClicked: Nav.push("Extend") }
    UiButton { text: "Новый гостевой доступ"; visible: !root.owner; glyph: "plus"; kind: "secondary"; Layout.fillWidth: true; onClicked: Nav.push("Pair") }
    UiButton { text: "Установить DNS-фильтр"; visible: !!root.services.shield && !root.services.shield.registered; enabled: root.available; Layout.fillWidth: true; onClicked: auth.execute({action:"install-shield"}) }
    UiButton {
        text: "Убрать с устройства"; glyph: "trash-2"; kind: "danger"; Layout.fillWidth: true
        enabled: root.available
        onClicked: Nav.ask("Убрать сервер?", "Из списка исчезнет эта запись. Службы VPS и закреплённые ключи останутся на месте.", "forget",{})
    }
}
