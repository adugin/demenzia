import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: page
    readonly property var dataModel: vpn.info
    readonly property var stateModel: vpn.live
    readonly property var node: dataModel.node
    readonly property bool hasNode: !!node.host
    readonly property bool compact: height < 631
    readonly property bool online: stateModel.connected
    readonly property bool blocked: stateModel.locked && !online
    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 20; anchors.rightMargin: 20
        anchors.topMargin: page.compact ? 10 : 19
        anchors.bottomMargin: page.compact ? 12 : 20
        spacing: 0
        RowLayout {
            Layout.fillWidth: true; spacing: 10
            Image { source: "qrc:/ui/mark.svg"; sourceSize: Qt.size(80,80); Layout.preferredWidth: 38; Layout.preferredHeight: 38; mipmap: true }
            Txt { text: "DemenziaVPN"; weight: Font.DemiBold; size: 19; Layout.fillWidth: true }
            UiButton { text: "Поделиться"; glyph: "share-2"; round: true; kind: "ghost"; visible: page.hasNode; onClicked: Nav.push("Share") }
            UiButton { objectName: "addServer"; text: "Добавить сервер"; glyph: "plus"; round: true; kind: "secondary"; onClicked: Nav.push("Setup") }
        }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            Column {
                anchors.centerIn: parent
                spacing: page.compact ? 14 : 21
                Item {
                    id: area
                    anchors.horizontalCenter: parent.horizontalCenter
                    width: page.width - 44
                    height: Math.min(298, parent.parent.height - (page.compact ? 92 : 82))
                    PowerDial {
                        objectName: "powerDial"
                        anchors.centerIn: parent
                        width: Math.max(140, Math.min(214, area.height * 0.762, page.width * .52)); height: width
                        active: page.online
                        locked: page.stateModel.locked
                        pending: page.stateModel.pending
                        enabled: !page.stateModel.busy && !pending && (page.stateModel.state !== "unknown" || locked)
                        text: pending ? (active || page.stateModel.stopping ? "Отключение…" : "Подключение…")
                              : active ? "Отключить" : locked ? "Разблокировать" : page.hasNode ? "Подключить" : "Начать"
                        onClicked: {
                            if (!page.hasNode && !active && !locked) Nav.push("Setup")
                            else vpn.run("toggle", {})
                        }
                    }
                }
                Column {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 7
                    Row {
                        anchors.horizontalCenter: parent.horizontalCenter; spacing: 8
                        Rectangle {
                            width: 8; height: 8; radius: 4; anchors.verticalCenter: parent.verticalCenter
                            color: page.stateModel.pending ? Theme.accent : page.online ? Theme.good : page.blocked ? Theme.bad : Theme.soft
                        }
                        Txt { text: page.stateModel.text; weight: Font.DemiBold; size: page.compact ? 16 : 18 }
                    }
                    Txt {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: !page.online
                        size: 13; color: Theme.muted
                        text: page.stateModel.pending ? "Дождитесь ответа службы" : page.blocked ? "Трафик вне VPN заблокирован"
                              : page.stateModel.state === "unknown" ? "Проверяем состояние сети"
                              : page.hasNode ? "Трафик идёт напрямую" : "Добавьте свой сервер для подключения"
                    }
                    Row {
                        visible: page.online; anchors.horizontalCenter: parent.horizontalCenter
                        spacing: 17
                        Repeater {
                            model: [{icon:"clock", value:page.stateModel.time}, {icon:"arrow-down", value:page.stateModel.rx}, {icon:"arrow-up", value:page.stateModel.tx}]
                            Row {
                                required property var modelData
                                spacing: 5
                                Glyph { name: modelData.icon; size: 15; color: Theme.muted; anchors.verticalCenter: parent.verticalCenter }
                                Txt { text: modelData.value || "—"; size: 13; color: Theme.muted }
                            }
                        }
                    }
                }
            }
        }
        Card {
            visible: page.hasNode
            RowItem {
                objectName: "serverSelector"; text: page.node.name || ""
                hint: page.dataModel.prefs.hideIp ? (page.node.guest ? "Гостевой доступ" : "Собственный VPS") : (page.node.host || "")
                tile: true; glyph: "server"; iconColor: Theme.accent; trailing: "chevron-down"
                enabled: !page.stateModel.busy
                onClicked: Nav.sheet("servers")
            }
            Divider { inset: 70 }
            RowItem {
                objectName: "protocolSelector"; text: page.dataModel.protocol.title || ""
                hint: page.dataModel.protocol.hint || ""
                tile: true; glyph: "lock-keyhole"; iconColor: Theme.muted; trailing: "chevron-down"
                enabled: !page.stateModel.busy
                onClicked: Nav.sheet("protocols")
            }
        }
        UiButton {
            visible: !page.hasNode; text: "Добавить сервер"; glyph: "plus"
            Layout.fillWidth: true; onClicked: Nav.push("Setup")
        }
        Row {
            visible: !!page.dataModel.lan
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: page.compact ? 10 : 17
            spacing: 7
            Glyph { name: "network"; color: Theme.soft; size: 16; anchors.verticalCenter: parent.verticalCenter }
            Txt { text: (page.dataModel.lan || "") + "  ·  вне VPN"; size: 13; color: Theme.soft }
        }
    }
}
