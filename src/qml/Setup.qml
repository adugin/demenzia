import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

ScreenPage {
    id: root
    objectName: "setupPage"
    property bool extend: false
    readonly property var existing: extend ? vpn.info.node : ({})
    property var selected: extend ? [] : ["kuz"]
    property bool filter: !extend
    property bool advanced: false
    title: extend ? "Добавить протоколы" : "Добавить сервер"
    intro: extend ? "Выберите дополнительные протоколы для сервера «" + (existing.name || "") + "». Установленные протоколы и DNS сохранятся."
                  : "Собственный VPS с Ubuntu x86-64. Клиент проверит SSH, установит выбранные протоколы и сохранит подключение."
    RowItem { visible: !root.extend; text: "Получить доступ от владельца"; glyph: "scan-qr-code"; onClicked: Nav.push("Pair") }
    Section { text: "Доступ к VPS" }
    Field {
        id: host; objectName: "setupHost"; placeholderText: "Публичный IPv4-адрес"
        text: root.existing.host || ""; readOnly: root.extend; visible: !root.extend || !vpn.info.prefs.hideIp
        inputMethodHints: Qt.ImhFormattedNumbersOnly; maximumLength: 15
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 10
        Field { id: user; objectName: "setupUser"; placeholderText: "Логин SSH"; text: root.existing.user || "root"; readOnly: root.extend; Accessible.name: "Логин SSH"; maximumLength: 31 }
        Field { id: port; objectName: "setupPort"; placeholderText: "Порт"; text: root.existing.port || "22"; readOnly: root.extend; Accessible.name: "Порт SSH"; Layout.maximumWidth: 92; inputMethodHints: Qt.ImhDigitsOnly; validator: IntValidator {bottom: 1; top: 65535} }
    }
    Password { id: secret; objectName: "setupPassword" }
    Txt { text: "Пароль не сохраняется. Для входа по ключу оставьте поле пустым. Для пользователя кроме root нужен sudo без пароля."; color: Theme.muted; Layout.fillWidth: true; size: 13 }
    Section { text: "Протоколы" }
    Card {
        Repeater {
            model: vpn.info.available
            RowItem {
                required property var modelData
                objectName: "setup-" + modelData.id
                readonly property bool installed: root.extend && root.existing.profiles.includes(modelData.id)
                text: modelData.title; hint: installed ? "Уже установлен" : modelData.hint
                glyph: value ? "circle-check" : "key-round"; iconColor: value ? Theme.accent : Theme.muted
                toggle: !installed; enabled: !installed; trailing: installed ? "check" : ""
                value: installed || root.selected.includes(modelData.id)
                onClicked: root.selected = value ? root.selected.filter(x => x !== modelData.id) : root.selected.concat([modelData.id])
            }
        }
    }
    Card {
        visible: !root.extend
        RowItem {
            text: "Блокировка рекламы"; hint: "DNS на сервере  ·  AdGuard Home"
            glyph: "shield-check"; toggle: true; value: root.filter
            onClicked: root.filter = !root.filter
        }
        Divider {}
        RowItem {
            text: "Название и DNS"; trailing: root.advanced ? "x" : "chevron-down"
            glyph: "settings-2"; onClicked: root.advanced = !root.advanced
        }
    }
    Field { id: aliasField; visible: root.advanced; placeholderText: "Название сервера"; text: root.existing.name || "Личный сервер"; maximumLength: 64 }
    Field { id: resolver; objectName: "setupDns"; visible: root.advanced; placeholderText: "DNS в туннеле"; text: root.existing.dns || "1.1.1.1"; maximumLength: 15 }
    Txt {
        visible: root.advanced && root.filter; Layout.fillWidth: true
        text: "При установленном AdGuard Home запросы внутри VPN обрабатывает серверный фильтр."
        size: 13; color: Theme.muted
    }
    UiButton {
        objectName: "installButton"; text: vpn.live.job === "provision" ? "Установка…" : "Установить и добавить"
        enabled: !vpn.live.busy && root.selected.length > 0 && host.text.length >= 7 && !!user.text && port.acceptableInput && !vpn.live.locked
        Layout.fillWidth: true
        onClicked: confirm.open()
    }
    Txt {
        visible: !vpn.live.busy; Layout.fillWidth: true; size: 13; color: Theme.muted
        text: vpn.live.locked ? "Сначала отключите VPN на этом устройстве." : "Используйте выделенный VPS. После установки клиент проверит новое соединение SSH. Подключение на устройстве включается отдельно."
    }
    Popup {
        id: confirm
        parent: Overlay.overlay; anchors.centerIn: parent
        width: Math.min(410,parent.width - 32); padding: 21; modal: true
        background: Rectangle { radius: 20; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 14
            Txt { text: root.extend ? "Добавить протоколы?" : "Настроить этот сервер?"; weight: Font.DemiBold; size: 20; Layout.fillWidth: true }
            Txt {
                Layout.fillWidth: true; size: 14; color: Theme.muted; wrapMode: Text.Wrap
                text: (root.extend && vpn.info.prefs.hideIp ? root.existing.name : user.text + "@" + host.text) + "  ·  SSH " + port.text + "\n\n" +
                      vpn.info.available.filter(p => root.selected.includes(p.id)).map(p => p.title).join(", ") +
                      (root.filter ? "\nAdGuard Home" : "") +
                      "\n\nБудут установлены зависимости и запущены службы VPN на VPS. Действующие привязки сохранятся."
            }
            UiButton {
                text: "Начать установку"; Layout.fillWidth: true
                onClicked: {
                    confirm.close()
                    vpn.run("provision", {name:aliasField.text, host:host.text, user:user.text, port:port.text, dns:resolver.text,
                                          profiles:root.selected, password:secret.text, shield:root.filter})
                    secret.clear()
                }
            }
            UiButton { text: "Отмена"; Layout.fillWidth: true; kind: "secondary"; onClicked: confirm.close() }
        }
    }
}
