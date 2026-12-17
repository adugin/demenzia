import QtQuick
import QtQuick.Layouts

ScreenPage {
    id: root
    objectName: "pairPage"
    title: "Получить доступ"
    readonly property bool ready: !vpn.live.locked && !vpn.live.busy
    property string profile: "kuz"
    property bool show: false
    readonly property var item: vpn.info.transfer
    intro: "Создайте запрос на этом устройстве, передайте его владельцу сервера и откройте полученный ответ."
    Section { text: "1   Запросить доступ"; visible: !transfer.digest }
    Card {
        visible: !transfer.digest
        RowItem {
            text: vpn.info.available.find(p => p.id === root.profile).title
            hint: "Протокол подключения"; glyph: "key-round"; trailing: root.show ? "x" : "chevron-down"
            onClicked: root.show = !root.show
        }
        Repeater {
            model: root.show ? vpn.info.available : []
            RowItem {
                required property var modelData
                text: modelData.title; hint: modelData.hint
                trailing: modelData.id === root.profile ? "check" : ""
                onClicked: { root.profile = modelData.id; root.show = false }
            }
        }
    }
    UiButton {
        objectName: "pairRequest"; text: "Создать запрос"; glyph: "qr-code"; Layout.fillWidth: true
        visible: !transfer.digest; enabled: root.ready; onClicked: vpn.run("pair",{profile:root.profile})
    }
    Section { text: "2   Открыть ответ владельца"; visible: !transfer.outgoing }
    TransferCard { id: transfer; expected: "grant" }
    UiButton {
        visible: transfer.outgoing; text: "Перейти к ответу"; kind: "secondary"; glyph: "arrow-right"
        Layout.fillWidth: true; onClicked: vpn.clearTransfer()
    }
    Field { id: label; visible: root.item.kind === "grant"; placeholderText: "Название сервера"; maximumLength: 64 }
    Txt {
        visible: !!root.item.replaces; Layout.fillWidth: true; size: 14; color: Theme.accent
        text: "Это обновит гостевой ключ выбранного протокола на этом сервере. Прежний ключ перестанет использоваться."
    }
    UiButton {
        objectName: "acceptAccess"; text: root.item.replaces ? "Обновить доступ" : "Добавить подключение"
        visible: root.item.kind === "grant"; enabled: root.ready && transfer.verified
        Layout.fillWidth: true; onClicked: vpn.run("accept",{name:label.text,verified:transfer.verified})
    }
    Txt {
        Layout.fillWidth: true; color: Theme.accent; size: 13; visible: !!text
        text: vpn.live.locked ? "Сначала отключите VPN." : vpn.live.note
    }
}
