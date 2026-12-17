import QtQuick
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Window

ApplicationWindow {
    id: win
    objectName: "mainWindow"
    width: 448; height: Math.min(796, Screen.desktopAvailableHeight - 48)
    minimumWidth: 372; minimumHeight: 628
    title: vpn.info.preview ? "DemenziaVPN  ·  Просмотр" : "DemenziaVPN"
    font.family: Theme.face
    color: Theme.bg
    visible: false
    property int tabIndex: 0
    readonly property var pages: ["Home", "Routes", "Shield", "Settings"]
    readonly property bool compact: height < 700
    property bool exiting: false
    function protectDraft(index) {
        let page = stack.depth && tabIndex === 1 ? (stack.get(0) as Routes) : null
        if (!page || !page.dirty) return false
        draft.destination = index
        draft.open()
        return true
    }
    function switchTab(index) {
        if (stack.busy || vpn.live.busy || draft.visible || leaving.visible || ask.visible) return
        if (index === tabIndex && stack.depth === 1) return
        if (index !== tabIndex && protectDraft(index)) return
        openTab(index)
    }
    function openTab(index) {
        if (sheet.visible) sheet.close()
        if (index === tabIndex && stack.depth > 1) {
            stack.pop(null, StackView.Immediate)
            return
        }
        tabIndex = index
        stack.clear(StackView.Immediate)
        stack.push("qrc:/ui/" + pages[index] + ".qml", {}, StackView.Immediate)
    }
    function back() {
        if (vpn.live.busy || ask.visible || draft.visible || leaving.visible) return
        if (sheet.opened) sheet.close()
        else if (stack.depth > 1) stack.pop()
        else if (tabIndex !== 0) switchTab(0)
    }
    function quitClient() {
        exiting = true
        vpn.clearSession()
        Qt.quit()
    }
    function finishExit() {
        if (vpn.live.locked || vpn.live.connected) leaving.open()
        else quitClient()
    }
    function requestExit() {
        if (vpn.live.busy || vpn.live.pending) { present("Дождитесь завершения операции", false); return }
        if (vpn.live.locked || vpn.live.connected || tabIndex === 1) {
            win.showNormal()
            win.requestActivate()
        }
        if (!protectDraft(-1)) finishExit()
    }
    function present(message, bad) {
        toastText.text = message
        toast.bad = bad
        toast.open()
        toastTimer.restart()
    }
    onClosing: function(close) {
        if (exiting) return
        close.accepted = false
        if (vpn.live.busy) win.present("Дождитесь завершения операции", false)
        else if (vpn.hideOnClose()) { vpn.clearSession(); win.hide() }
        else win.requestExit()
    }
    Component.onCompleted: {
        Theme.light = Qt.binding(function(){ return vpn.info.prefs.light })
        Theme.motion = Qt.binding(function(){ return vpn.info.prefs.motion })
    }
    Shortcut { sequence: "Esc"; onActivated: win.back() }
    Shortcut { sequence: "Alt+Left"; onActivated: win.back() }
    Shortcut { sequence: "Ctrl+1"; onActivated: win.switchTab(0) }
    Shortcut { sequence: "Ctrl+2"; onActivated: win.switchTab(1) }
    Shortcut { sequence: "Ctrl+3"; onActivated: win.switchTab(2) }
    Shortcut { sequence: "Ctrl+4"; onActivated: win.switchTab(3) }
    Connections {
        target: Nav
        function onPush(page) {
            if (stack.busy || vpn.live.busy) return
            if (page === "Extend") stack.push("qrc:/ui/Setup.qml", {extend:true})
            else stack.push("qrc:/ui/" + page + ".qml")
        }
        function onPop() { win.back() }
        function onHome() { win.switchTab(0) }
        function onExitRequested() { win.requestExit() }
        function onTab(index) { win.switchTab(index) }
        function onSheet(kind) { sheet.kind = kind; sheet.open() }
        function onMessage(text, error) { win.present(text,error) }
        function onAsk(title, detail, action, options) {
            ask.heading = title; ask.detail = detail; ask.action = action
            ask.options = options; ask.open()
        }
    }
    Connections {
        target: vpn
        function onMessage(text, error) { win.present(text, error) }
        function onNavigate(page) {
            if (page === "Home") win.switchTab(0)
            else if (page === "Exit") win.quitClient()
            else if (page === "Back") win.back()
            else Nav.push(page)
        }
        function onTrustRequired(host, kind, digest) {
            ask.heading = "Проверка ключа SSH"
            ask.detail = "Сверьте отпечаток в консоли провайдера.\n\n" + host + " · " + kind + "\n" + digest
            ask.action = "trust"; ask.options = {}; ask.open()
        }
    }
    Item {
        id: body
        width: Math.min(560, parent.width); height: parent.height
        anchors.horizontalCenter: parent.horizontalCenter
        StackView {
            id: stack
            objectName: "stack"
            width: parent.width
            height: parent.height - navBar.height
            initialItem: "qrc:/ui/Home.qml"
            clip: true
            pushEnter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.brisk } }
            pushExit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.brisk } }
            popEnter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Theme.brisk } }
            popExit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Theme.brisk } }
        }
        Rectangle {
            id: navBar
            visible: stack.depth <= 1
            width: parent.width
            height: visible ? (win.compact ? 66 : 80) : 0
            anchors.bottom: parent.bottom
            color: Theme.light ? Theme.surface : "#161618"
            Rectangle { width: parent.width; height: 1; color: Theme.line }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                spacing: 0
                Repeater {
                    model: ["Главная", "Маршруты", "Защита", "Настройки"]
                    AbstractButton {
                        id: tab
                        required property int index
                        required property string modelData
                        readonly property bool active: win.tabIndex === index
                        objectName: "tab" + index
                        text: modelData
                        hoverEnabled: true
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                        Accessible.name: text
                        Accessible.role: Accessible.PageTab
                        Accessible.selected: active
                        onClicked: if (!active) win.switchTab(index)
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle {
                            anchors.margins: 5
                            color: tab.hovered ? Theme.raised : "transparent"
                            border.color: tab.visualFocus ? Theme.accent : "transparent"; radius: 14
                        }
                        contentItem: Item {
                            Column {
                                anchors.centerIn: parent; spacing: 6
                                Glyph {
                                    anchors.horizontalCenter: parent.horizontalCenter; size: 23
                                    name: ["house","git-fork","shield-check","settings-2"][tab.index]
                                    color: tab.active ? Theme.accent : Theme.muted
                                }
                                Txt {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: tab.text; size: 12; weight: Font.Medium
                                    color: tab.active ? Theme.accent : Theme.muted
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    Rectangle {
        anchors.fill: parent; visible: vpn.live.busy && !vpn.live.pending
        color: "#90000000"; z: 10
        MouseArea { anchors.fill: parent }
        Card {
            width: Math.min(parent.width - 44, 382); pad: 21; gap: 15
            anchors.centerIn: parent
            Txt { text: vpn.live.note; size: 17; weight: Font.DemiBold; Layout.fillWidth: true }
            ProgressBar { Layout.fillWidth: true; indeterminate: true; visible: parent.visible }
            Txt { text: "Дождитесь завершения. Может потребоваться системное подтверждение."; size: 13; color: Theme.muted; Layout.fillWidth: true }
        }
    }
    Drawer {
        id: sheet
        objectName: "picker"
        property string kind: "protocols"
        readonly property bool protocols: kind === "protocols"
        edge: Qt.BottomEdge
        modal: true; interactive: true
        width: body.width; x: (win.width - width) / 2
        height: Math.min(win.height - 36, pickerColumn.implicitHeight + 28)
        padding: 0
        background: Rectangle {
            topLeftRadius: 26; topRightRadius: 26; color: Theme.surface
        }
        contentItem: Flickable {
            contentWidth: width
            contentHeight: pickerColumn.implicitHeight + 28
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ColumnLayout {
                id: pickerColumn
                width: parent.width - 32; x: 16; spacing: 4
                Rectangle { Layout.alignment: Qt.AlignHCenter; Layout.topMargin: 11; implicitWidth: 42; implicitHeight: 4; radius: 2; color: Theme.line }
                RowLayout {
                    Layout.fillWidth: true; Layout.leftMargin: 9; Layout.topMargin: 8
                    Txt { text: sheet.protocols ? "Протокол" : "Мои серверы"; weight: Font.DemiBold; size: 22; Layout.fillWidth: true }
                    UiButton { glyph: "x"; round: true; kind: "ghost"; text: "Закрыть"; onClicked: sheet.close() }
                }
                Repeater {
                    model: sheet.protocols ? vpn.info.protocols : vpn.info.servers
                    RowItem {
                        required property var modelData
                        readonly property bool current: sheet.protocols ? modelData.id === vpn.info.node.protocol : modelData.host === vpn.info.node.host
                        enabled: !vpn.live.locked || current
                        text: sheet.protocols ? modelData.title : modelData.name
                        hint: sheet.protocols ? modelData.hint : modelData.display
                        glyph: sheet.protocols ? "key-round" : "server"
                        iconColor: current ? Theme.accent : Theme.muted
                        trailing: current ? "check" : ""
                        onClicked: {
                            sheet.close()
                            if (!current) vpn.run(sheet.protocols ? "protocol" : "server", {id: sheet.protocols ? modelData.id : modelData.host})
                        }
                    }
                }
                Txt {
                    visible: vpn.live.locked; size: 14; color: Theme.muted
                    Layout.fillWidth: true; Layout.margins: 10
                    text: "Отключите VPN, чтобы изменить подключение."
                }
                UiButton {
                    visible: !sheet.protocols && !vpn.live.locked
                    Layout.fillWidth: true; kind: "secondary"; glyph: "plus"; text: "Добавить сервер"
                    onClicked: { sheet.close(); Nav.push("Setup") }
                }
            }
        }
    }
    Popup {
        id: draft
        property int destination: 0
        function proceed() {
            close()
            if (destination === -1) win.finishExit()
            else win.openTab(destination)
        }
        modal: true; focus: true; closePolicy: Popup.CloseOnEscape
        width: Math.min(408, parent.width - 36); anchors.centerIn: parent; padding: 20
        background: Rectangle { radius: 21; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 12
            Txt { text: "Сохранить маршруты?"; size: 20; weight: Font.DemiBold; Layout.fillWidth: true }
            Txt {
                text: vpn.live.locked ? "Сейчас VPN подключён. Можно вернуться к списку или отменить правки."
                      : "Изменения начнут действовать при следующем подключении."
                size: 14; color: Theme.muted; Layout.fillWidth: true
            }
            UiButton {
                objectName: "saveDraft"; text: "Сохранить"; visible: !vpn.live.locked; Layout.fillWidth: true
                onClicked: {
                    const page = stack.get(0) as Routes
                    if (page && page.commit()) draft.proceed()
                    else draft.close()
                }
            }
            UiButton { objectName: "stayDraft"; text: "Продолжить редактировать"; Layout.fillWidth: true; kind: "secondary"; onClicked: draft.close() }
            UiButton { objectName: "dropDraft"; text: "Без сохранения"; Layout.fillWidth: true; kind: "danger"; onClicked: draft.proceed() }
        }
    }
    Popup {
        id: leaving
        modal: true; focus: true; closePolicy: Popup.CloseOnEscape
        width: Math.min(408, parent.width - 36); anchors.centerIn: parent; padding: 20
        background: Rectangle { radius: 21; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 12
            Txt { text: "Завершить приложение?"; size: 20; weight: Font.DemiBold; Layout.fillWidth: true }
            Txt {
                text: vpn.live.connected ? "Служба может сохранить подключение после закрытия окна."
                      : "Без отключения останется сетевая блокировка."
                size: 14; color: Theme.muted; Layout.fillWidth: true
            }
            UiButton { objectName: "stopAndQuit"; text: "Отключить и выйти"; Layout.fillWidth: true; onClicked: { leaving.close(); vpn.run("disconnectExit",{}) } }
            UiButton { text: "Выйти без отключения"; Layout.fillWidth: true; kind: "secondary"; onClicked: win.quitClient() }
            UiButton { objectName: "cancelExit"; text: "Отмена"; Layout.fillWidth: true; kind: "ghost"; onClicked: leaving.close() }
        }
    }
    Popup {
        id: ask
        property string heading
        property string detail
        property string action
        property var options
        modal: true; focus: true; closePolicy: Popup.NoAutoClose
        width: Math.min(408, parent.width - 36); anchors.centerIn: parent
        padding: 20
        background: Rectangle { radius: 21; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 16
            Txt { text: ask.heading; size: 20; weight: Font.DemiBold; Layout.fillWidth: true }
            Txt { text: ask.detail; size: 14; wrapMode: Text.Wrap; color: Theme.muted; Layout.fillWidth: true }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                UiButton { Layout.fillWidth: true; text: "Отмена"; kind: "secondary"; onClicked: { ask.close(); if (ask.action === "trust") vpn.trust(false) } }
                UiButton { Layout.fillWidth: true; text: ask.action === "trust" ? "Доверять" : "Продолжить"; onClicked: { ask.close(); if (ask.action === "trust") vpn.trust(true); else vpn.run(ask.action,ask.options) } }
            }
        }
    }
    Popup {
        id: toast
        property bool bad: false
        width: Math.min(win.width - 32, 490); x: (parent.width - width)/2
        y: win.height - height - navBar.height - 12
        padding: 15
        background: Rectangle { color: Theme.raised; border.color: toast.bad ? Theme.bad : Theme.line; radius: 16 }
        contentItem: Txt { id: toastText; color: toast.bad ? Theme.bad : Theme.ink; size: 14; wrapMode: Text.Wrap }
        Timer { id: toastTimer; interval: toast.bad ? 7500 : 3700; onTriggered: toast.close() }
    }
}
