import QtQuick
import QtQuick.Layouts
import QtQuick.Dialogs

ScreenPage {
    id: root
    objectName: "sharePage"
    title: "Поделиться"
    property string code: ""
    Section { text: "Доступ к VPN" }
    Card {
        RowItem {
            objectName: "manageDevices"; visible: vpn.info.capabilities.manage
            text: "Выдать или отозвать доступ"; glyph: "user-round-plus"; iconColor: Theme.accent; tile: true
            hint: vpn.info.node.name || ""; onClicked: Nav.push("Devices")
        }
        Divider { visible: vpn.info.capabilities.manage }
        RowItem {
            objectName: "pairDevice"; text: "Получить доступ"; glyph: "scan-qr-code"
            hint: "Запрос и ответ по коду, файлу или QR"; onClicked: Nav.push("Pair")
        }
    }
    Section { text: "Правила маршрутизации" }
    Card {
        RowItem {
            text: "Показать QR-код"; glyph: "qr-code"
            hint: "Только адреса, маски и группы GeoSite"
            onClicked: root.code = vpn.routeCode()
        }
        Divider {}
        RowItem { text: "Сохранить список в JSON"; glyph: "file-down"; onClicked: save.open() }
        Divider {}
        RowItem { text: "Импортировать правила"; glyph: "file-up"; onClicked: Nav.tab(1) }
    }
    Rectangle {
        Layout.alignment: Qt.AlignHCenter
        implicitWidth: Math.min(root.width-64,338); implicitHeight: implicitWidth
        color: "white"; radius: 15; visible: !!root.code
        Image { anchors.fill: parent; anchors.margins: 8; source: root.code; fillMode: Image.PreserveAspectFit; smooth: false }
    }
    UiButton {
        visible: !!root.code; text: "Сохранить QR-код"; kind: "secondary"; glyph: "download"; Layout.fillWidth: true
        onClicked: saveCode.open()
    }
    Txt {
        text: "Эти файлы не дают доступа к VPS. Проверьте список перед передачей, он может содержать личные домены."
        Layout.fillWidth: true; color: Theme.muted; size: 14
    }
    FileDialog {
        id: save; title: "Экспорт маршрутов"; fileMode: FileDialog.SaveFile; defaultSuffix: "json"
        onAccepted: vpn.run("exportRules",{url:selectedFile.toString(),routing:vpn.info.routing})
    }
    FileDialog {
        id: saveCode; title: "Сохранить QR-код"; fileMode: FileDialog.SaveFile; defaultSuffix: "png"
        onAccepted: vpn.run("exportCode",{url:selectedFile.toString()})
    }
}
