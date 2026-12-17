import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs

ColumnLayout {
    id: root
    property string expected: "grant"
    readonly property var item: vpn.info.transfer
    readonly property bool outgoing: !!item.outgoing
    property bool verified: false
    property string digest: item.fingerprint || ""
    onDigestChanged: verified = false
    Layout.fillWidth: true; spacing: 12
    RowLayout {
        visible: !root.digest; Layout.fillWidth: true; spacing: 9
        UiButton {
            Layout.fillWidth: true; kind: "secondary"; glyph: "file-up"; text: "Открыть файл"
            onClicked: open.open(); enabled: !vpn.live.busy
        }
        UiButton {
            objectName: "pasteAccess"; Layout.fillWidth: true; kind: "secondary"; glyph: "copy"; text: "Вставить"
            onClicked: vpn.run("importAccess", {kind:root.expected}); enabled: !vpn.live.busy
        }
    }
    Txt {
        visible: !root.digest; Layout.fillWidth: true; size: 13; color: Theme.muted
        text: "Файл .dmz-access, изображение с QR-кодом или код из буфера обмена."
    }
    Card {
        visible: !!root.digest; pad: 16; gap: 9
        RowLayout {
            Layout.fillWidth: true; spacing: 12
            Glyph { name: "fingerprint"; color: Theme.accent; size: 27 }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Txt { Layout.fillWidth: true; weight: Font.DemiBold; text: (root.item.kind === "grant" ? "Доступ" : "Запрос") + "  ·  " + (root.item.title || "") }
                Txt { Layout.fillWidth: true; size: 13; color: Theme.muted; visible: !!root.item.port; text: (vpn.info.prefs.hideIp ? "Адрес скрыт" : root.item.host || "") + "  ·  TCP " + (root.item.port || "") }
            }
            UiButton { objectName: "clearTransfer"; glyph: "x"; text: "Закрыть код"; kind: "ghost"; round: true; enabled: !vpn.live.busy; onClicked: vpn.clearTransfer() }
        }
        Txt {
            text: root.digest; weight: Font.DemiBold; size: 16; color: Theme.accent
            Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; lineHeight: 1.3
        }
        Txt {
            text: root.outgoing ? "Передайте код адресату. Сверьте эти группы символов лично или по телефону."
                  : "Сверьте все группы символов с отправителем лично или по телефону."
            Layout.fillWidth: true; size: 13; color: Theme.muted
        }
        RowItem {
            objectName: "verifyAccess"; visible: !root.outgoing; glyph: "badge-check"
            text: "Отпечаток совпадает"; toggle: true; value: root.verified
            onClicked: root.verified = !root.verified
        }
    }
    Rectangle {
        visible: root.outgoing; Layout.alignment: Qt.AlignHCenter
        implicitWidth: Math.max(1, Math.min(root.width, 374)); implicitHeight: implicitWidth
        color: "white"; radius: 17
        Image {
            source: root.item.code || ""; anchors.fill: parent; anchors.margins: 6
            fillMode: Image.PreserveAspectFit; smooth: false; cache: false
        }
    }
    UiButton {
        visible: root.outgoing; text: "Скопировать код"; glyph: "copy"; Layout.fillWidth: true
        onClicked: vpn.run("copyAccess",{})
    }
    RowLayout {
        visible: root.outgoing; Layout.fillWidth: true; spacing: 10
        UiButton { text: "Файл доступа"; kind: "secondary"; glyph: "file-down"; Layout.fillWidth: true; onClicked: save.open() }
        UiButton { text: "QR в PNG"; kind: "secondary"; glyph: "qr-code"; Layout.fillWidth: true; onClicked: png.open() }
    }
    Txt {
        visible: root.outgoing; Layout.fillWidth: true; size: 13; color: Theme.muted
        text: root.item.kind === "request" ? "Закрытый ключ хранится на этом устройстве. После выдачи доступа откройте ответ здесь же."
              : "Код содержит адрес VPS и действует только с ключом получателя. Не публикуйте его."
    }
    FileDialog {
        id: open; title: "Код доступа"; fileMode: FileDialog.OpenFile
        nameFilters: ["DemenziaVPN (*.dmz-access *.png *.jpg *.jpeg)", "Все файлы (*)"]
        onAccepted: vpn.run("importAccess",{kind:root.expected, url:selectedFile.toString()})
    }
    FileDialog {
        id: save; title: "Сохранить код"; fileMode: FileDialog.SaveFile; defaultSuffix: "dmz-access"
        nameFilters: ["DemenziaVPN (*.dmz-access)"]
        onAccepted: vpn.run("exportAccess",{url:selectedFile.toString()})
    }
    FileDialog {
        id: png; title: "Сохранить QR-код"; fileMode: FileDialog.SaveFile; defaultSuffix: "png"
        nameFilters: ["PNG (*.png)"]
        onAccepted: vpn.run("exportAccess",{url:selectedFile.toString()})
    }
    Component.onDestruction: if (typeof vpn !== "undefined" && vpn) vpn.clearTransfer()
}
