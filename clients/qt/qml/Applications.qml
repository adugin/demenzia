import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ScreenPage {
    id: root
    objectName: "appsPage"
    title: "Приложения"
    readonly property bool direct: !!vpn.info.prefs.apps
    readonly property bool ready: !!vpn.live.appRouting && vpn.live.connected
    readonly property bool canRun: ready && !vpn.live.busy
    readonly property var pins: vpn.info.favorites
    property bool onlyPins: false
    Component.onCompleted: vpn.run("programs", {})
    Card {
        RowItem {
            objectName: "toggleAppRoutes"; text: "Запуск в обход VPN"; glyph: "monitor"; tile: true
            hint: root.ready ? "Исключения действуют" : vpn.live.locked ? "Для изменения отключите VPN"
                  : root.direct ? "При следующем подключении" : "Выключено"
            toggle: true; value: root.direct; iconColor: root.ready ? Theme.good : Theme.muted
            enabled: !vpn.live.locked && !vpn.live.busy
            onClicked: vpn.run("setting",{name:"apps",value:!root.direct})
        }
    }
    Txt {
        Layout.fillWidth: true; color: Theme.muted; size: 14
        text: "Закройте программу, подключите VPN и запустите её здесь. Её новые соединения TCP и UDP пойдут напрямую. DNS остаётся в VPN."
    }
    Card {
        visible: root.ready
        RowItem {
            objectName: "checkSockets"; glyph: "network"; trailing: "refresh-cw"
            text: vpn.info.sockets < 0 ? "Проверить соединения" : "Сокетов в группе  ·  " + vpn.info.sockets
            hint: vpn.info.sockets === 0 ? "Нет активных соединений. Проверьте, не осталась ли открытой старая копия."
                : "Общее число для группы на момент проверки"
            enabled: root.canRun; onClicked: vpn.run("sockets",{})
        }
    }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        Field { id: query; objectName: "appSearch"; placeholderText: "Найти приложение" }
        UiButton {
            glyph: "refresh-cw"; text: "Обновить список"; round: true; kind: "secondary"
            enabled: !vpn.live.busy; onClicked: vpn.run("programs",{})
        }
    }
    RowLayout {
        Layout.fillWidth: true
        UiButton { text: "Все"; kind: root.onlyPins ? "ghost" : "accent"; Layout.fillWidth: true; onClicked: root.onlyPins = false }
        UiButton { text: "Избранные  ·  " + root.pins.length; kind: root.onlyPins ? "accent" : "ghost"; Layout.fillWidth: true; onClicked: root.onlyPins = true }
    }
    Card {
        ListView {
            id: apps
            Layout.fillWidth: true; implicitHeight: Math.min(Math.max(86,contentHeight),360)
            clip: true; boundsBehavior: Flickable.StopAtBounds; ScrollBar.vertical: ScrollBar {}
            model: {
                let term = query.text.toLowerCase().trim()
                return vpn.info.programs.filter(p => (!root.onlyPins || root.pins.includes(p.id)) &&
                    (!term || (p.name+" "+p.id).toLowerCase().includes(term)))
            }
            onModelChanged: positionViewAtBeginning()
            delegate: RowLayout {
                required property var modelData
                width: ListView.view.width; spacing: 5
                property bool pinned: root.pins.includes(modelData.id)
                UiButton {
                    objectName: "pin-" + modelData.id
                    glyph: pinned ? "circle-check" : "plus"; kind: pinned ? "accent" : "ghost"
                    text: (pinned ? "Убрать из избранных " : "В избранные ") + modelData.name
                    round: true; enabled: !modelData.reason && !vpn.live.busy
                    Layout.leftMargin: 8; onClicked: vpn.run("favorite",{id:modelData.id})
                }
                RowItem {
                    objectName: "launch-" + modelData.id
                    text: modelData.name
                    hint: modelData.reason || (root.ready ? "Запустить напрямую" : modelData.id)
                    trailing: modelData.reason ? "lock-keyhole" : root.ready ? "arrow-right" : ""
                    ink: modelData.reason ? Theme.muted : Theme.ink
                    enabled: !modelData.reason && root.canRun
                    onClicked: vpn.run("launch",{id:modelData.id})
                }
            }
            Txt {
                anchors.centerIn: parent; size: 14; color: Theme.muted; visible: !apps.count
                text: vpn.live.job === "programs" ? "Читаю список…" : root.onlyPins ? "Нет избранных программ" : "Программы не найдены"
            }
        }
    }
    Txt {
        Layout.fillWidth: true; size: 13; color: Theme.muted
        text: "Избранное помогает найти программу. Для прямого выхода нужен запуск отсюда. Правило действует на всю группу процессов пользователя и имеет приоритет над списком сайтов. Приложения, которые передают запрос уже запущенной копии, могут остаться в VPN."
    }
}
