import QtQuick
import QtQuick.Layouts

ScreenPage {
    id: root
    objectName: "devicesPage"
    title: "Устройства"
    readonly property var item: vpn.info.transfer
    readonly property bool ready: vpn.info.capabilities.manage && !vpn.live.locked && !vpn.live.busy
    readonly property var list: vpn.info.access.devices || []
    property string selected: ""
    property string revoking: ""
    intro: "Каждое устройство получает свой ключ и порт. Отзыв доступа затронет только выбранное устройство."
    Section { text: "Запрос с другого устройства"; visible: !transfer.outgoing }
    TransferCard { id: transfer; expected: "request" }
    Field {
        id: label; objectName: "guestName"; visible: root.item.kind === "request"
        placeholderText: "Например, домашний ноутбук"; maximumLength: 48
    }
    Section { text: "Доступ к VPS"; visible: !transfer.outgoing }
    Auth { id: auth; action: "devices"; visible: !transfer.outgoing }
    UiButton {
        objectName: "issueAccess"; visible: root.item.kind === "request"; Layout.fillWidth: true
        enabled: root.ready && transfer.verified && !!label.text.trim()
        text: "Выдать доступ"; glyph: "user-round-plus"
        onClicked: auth.execute({action:"issue",name:label.text,verified:transfer.verified})
    }
    UiButton {
        visible: transfer.outgoing; text: "К списку устройств"; Layout.fillWidth: true
        kind: "secondary"; onClicked: { label.clear(); vpn.clearTransfer() }
    }
    UiButton {
        objectName: "listDevices"; visible: !transfer.digest; Layout.fillWidth: true; enabled: root.ready
        text: vpn.info.access.devices ? "Обновить список" : "Показать устройства"; glyph: "refresh-cw"
        onClicked: { root.revoking = ""; auth.execute({action:"list"}) }
    }
    Txt {
        text: "Гостевых подключений пока нет."; color: Theme.muted; Layout.fillWidth: true; size: 14
        visible: !!vpn.info.access.devices && !root.list.length && !transfer.digest
    }
    Section { text: "Гостевые профили  ·  " + root.list.length; visible: root.list.length > 0 && !transfer.digest }
    Repeater {
        model: transfer.digest ? [] : root.list
        Card {
            id: guest
            required property var modelData
            property var row: modelData
            readonly property bool open: root.selected === row.id
            RowItem {
                text: row.name; glyph: "laptop"; tile: true; iconColor: row.active ? Theme.good : Theme.muted
                hint: row.title + "  ·  TCP " + (46400 + row.channel) + (row.active ? "\nДоступ включён" : "\nПриостановлен")
                trailing: guest.open ? "x" : "chevron-down"
                onClicked: { root.revoking = ""; root.selected = root.selected === row.id ? "" : row.id }
            }
            ColumnLayout {
                visible: guest.open; Layout.fillWidth: true; spacing: 0
                Divider {}
                RowItem {
                    text: "Показать код доступа"; glyph: "qr-code"; enabled: root.ready
                    onClicked: auth.execute({action:"code",id:row.id})
                }
                RowItem {
                    text: row.active ? "Приостановить" : "Возобновить"; glyph: row.active ? "unplug" : "power"
                    enabled: root.ready; onClicked: auth.execute({action:row.active ? "stop" : "start",id:row.id})
                }
                RowItem {
                    text: "Отозвать доступ"; glyph: "trash-2"; enabled: root.ready
                    onClicked: root.revoking = row.id
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.margins: 14; visible: root.revoking === row.id
                    Txt { text: "Соединение будет закрыто. Для повторного доступа понадобится новый запрос."; size: 14; Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        UiButton { text: "Отмена"; kind: "secondary"; Layout.fillWidth: true; onClicked: root.revoking = "" }
                        UiButton {
                            text: "Отозвать"; kind: "danger"; enabled: root.ready; Layout.fillWidth: true
                            onClicked: { auth.execute({action:"revoke",id:row.id}); root.revoking = "" }
                        }
                    }
                }
            }
        }
    }
}
