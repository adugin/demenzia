import QtQuick
import QtQuick.Layouts

ScreenPage {
    id: root
    objectName: "settingsPage"
    back: false
    title: "Настройки"
    readonly property var prefs: vpn.info.prefs
    readonly property var cap: vpn.info.capabilities
    function flip(name) { vpn.run("setting",{name:name,value:!prefs[name]}) }
    Section { text: "Подключение" }
    Card {
        RowItem {
            visible: !!vpn.info.node.host
            text: vpn.info.node.name || ""; glyph: "server"; iconColor: Theme.accent; tile: true
            hint: vpn.info.node.guest ? "Гостевое подключение" : "Управление VPS, протоколы и DNS"; onClicked: Nav.push("Server")
        }
        Divider { visible: !!vpn.info.node.host }
        RowItem { text: "Список серверов"; glyph: "globe"; detail: String(vpn.info.servers.length); trailing: "chevron-down"; onClicked: Nav.sheet("servers") }
        Divider {}
        RowItem { text: "Добавить сервер"; glyph: "plus"; onClicked: Nav.push("Setup") }
        Divider {}
        RowItem { text: "Поделиться"; glyph: "share-2"; onClicked: Nav.push("Share") }
        Divider {}
        RowItem { objectName: "appLauncher"; text: "Приложения в обход VPN"; glyph: "monitor"; onClicked: Nav.push("Applications") }
    }
    Section { text: "Безопасность" }
    Card {
        RowItem { text: "Блокировка при обрыве"; glyph: "lock-keyhole"; detail: "Включена"; onClicked: Nav.push("Connection") }
        Divider {}
        RowItem { text: "Скрывать адрес сервера"; glyph: "eye-off"; toggle: true; value: root.prefs.hideIp; onClicked: root.flip("hideIp") }
        Divider {}
        RowItem { text: "Копия настроек"; glyph: "hard-drive"; onClicked: Nav.push("Backup") }
    }
    Section { text: "Приложение" }
    Card {
        Repeater {
            model: [{id:"light",title:"Светлая тема",icon:"sun",show:true}, {id:"motion",title:"Анимация",icon:"zap",show:true},
                {id:"startup",title:"Запускать при входе",icon:"power",show:root.cap.startup},
                {id:"autoConnect",title:"Подключать при автозапуске",icon:"link-2",show:root.prefs.startup},
                {id:"tray",title:"При закрытии сворачивать в трей",icon:"monitor",show:root.cap.tray},
                {id:"notify",title:"Уведомления в трее",icon:"info",show:root.cap.tray && root.prefs.tray}]
            RowItem {
                required property var modelData
                visible: modelData.show; objectName: "option-" + modelData.id
                text: modelData.title; glyph: modelData.icon; toggle: true
                value: !!root.prefs[modelData.id]; onClicked: root.flip(modelData.id)
            }
        }
    }
    Section { text: "Поддержка" }
    Card {
        RowItem { text: "Диагностика"; glyph: "logs"; onClicked: Nav.push("Diagnostics") }
        Divider {}
        RowItem { text: "О приложении"; glyph: "info"; onClicked: Nav.push("About") }
        Divider {}
        RowItem { text: "Завершить приложение"; glyph: "power"; onClicked: Nav.exitRequested() }
    }
}
