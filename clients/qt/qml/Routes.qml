import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ScreenPage {
    id: root
    objectName: "routesPage"
    title: "Маршруты"
    back: false
    property string mode: vpn.info.routing.mode
    property var rules: vpn.info.routing.rules.slice()
    property string result
    readonly property bool dirty: !!entry.text.trim() || mode !== vpn.info.routing.mode || JSON.stringify(rules) !== JSON.stringify(vpn.info.routing.rules)
    function settings() { return {"mode":mode, "rules":rules} }
    function commit() {
        if (entry.text.trim()) {
            let parsed = vpn.parseRules(entry.text)
            if (!parsed.length) return false
            appendRules(parsed)
            if (entry.text.trim()) return false
        }
        if (!vpn.saveRoutes(settings())) return false
        mode = vpn.info.routing.mode
        rules = vpn.info.routing.rules.slice()
        return true
    }
    function appendRules(items) {
        if (!items.length) return
        const next = rules.slice()
        for (let value of items) if (!next.includes(value)) next.push(value)
        if (next.length > 2048) { Nav.message("Слишком много правил. Используйте GeoSite", true); return }
        if (next.length === rules.length) { entry.clear(); Nav.message("Правило уже в списке", false) }
        else {
            rules = next
            result = ""
            if (mode === "all") mode = "exclude"
            entry.clear()
        }
    }
    function removeRule(item) { rules = rules.filter(x => x !== item); result = "" }
    Card {
        visible: !!vpn.info.lan
        RowItem {
            text: vpn.info.lan + "  ·  напрямую"
            hint: "Постоянное исключение для локальной сети и SSH"
            glyph: "network"; iconColor: Theme.good; trailing: "lock-keyhole"
            onClicked: Nav.message("Закреплено при установке клиента и действует во всех режимах",false)
        }
    }
    Section { text: vpn.info.prefs.apps ? "Маршруты для сайтов" : "Трафик этого устройства" }
    Card {
        Repeater {
            model: [{id:"all",title:vpn.info.prefs.apps ? "Все сайты через VPN" : "Весь трафик через VPN"}, {id:"exclude",title:"Кроме выбранных сайтов"}, {id:"include",title:"Только выбранные сайты"}]
            RowItem {
                required property var modelData
                readonly property bool chosen: root.mode === modelData.id
                objectName: "mode-" + modelData.id
                text: modelData.title
                glyph: chosen ? "circle-check" : "globe"
                iconColor: chosen ? Theme.accent : Theme.muted
                ink: chosen ? Theme.accent : Theme.ink
                trailing: chosen ? "check" : ""
                onClicked: { root.mode = modelData.id; root.result = "" }
            }
        }
    }
    Txt {
        text: root.mode === "all" ? "Правила из списка сохраняются и сейчас не применяются."
              : root.mode === "exclude" ? "Выбранные адреса откроются напрямую. Остальные — через VPN."
              : "Через VPN пойдут только адреса из списка. Остальной трафик выйдет напрямую."
        color: root.mode === "include" ? Theme.accent : Theme.muted; size: 13; Layout.fillWidth: true
    }
    Section { text: "Правила  ·  " + root.rules.length }
    RowLayout {
        Layout.fillWidth: true; spacing: 8
        Field {
            id: entry; objectName: "routeEntry"; placeholderText: "Домен, *.example.org, IP или CIDR"
            font.pixelSize: 14
            onAccepted: root.appendRules(vpn.parseRules(text))
        }
        UiButton { objectName: "addRoute"; text: "Добавить"; glyph: "plus"; round: true; enabled: !!entry.text.trim(); onClicked: root.appendRules(vpn.parseRules(entry.text)) }
    }
    UiButton {
        text: "Добавить группу GeoSite"; kind: "secondary"; glyph: "blocks"
        Layout.fillWidth: true; onClicked: groups.open()
    }
    Card {
        RowItem {
            text: "Исключения для приложений"; glyph: "monitor"
            hint: vpn.info.prefs.apps ? "Запуск отсюда важнее правил для сайтов" : "Выбрать программу для прямого выхода"
            onClicked: Nav.push("Applications")
        }
    }
    Card {
        visible: root.rules.length > 0
        ListView {
            id: list
            Layout.fillWidth: true
            implicitHeight: Math.min(contentHeight, 218)
            clip: true
            model: root.rules
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: RowItem {
                required property string modelData
                width: ListView.view.width
                text: modelData
                trailing: "trash-2"; glyph: text.startsWith("geosite:") ? "blocks" : "globe"
                Accessible.name: "Убрать " + text
                onClicked: root.removeRule(modelData)
            }
        }
    }
    UiButton {
        objectName: "saveRoutes"
        text: vpn.live.locked ? "Отключите VPN для сохранения" : root.dirty ? "Сохранить маршруты" : "Маршруты сохранены"
        Layout.fillWidth: true
        enabled: root.dirty && !vpn.live.locked
        onClicked: root.commit()
    }
    RowLayout {
        Layout.fillWidth: true
        UiButton { text: "Импорт"; kind: "secondary"; glyph: "file-down"; Layout.fillWidth: true; onClicked: openFile.open() }
        UiButton { text: "Экспорт"; kind: "secondary"; glyph: "file-up"; Layout.fillWidth: true; onClicked: saveFile.open() }
    }
    Section { text: "Проверить правило" }
    RowLayout {
        Layout.fillWidth: true
        Field { id: query; placeholderText: "Домен или IPv4"; onAccepted: test.clicked() }
        UiButton { id: test; text: "Проверить"; kind: "secondary"; enabled: !!query.text.trim(); onClicked: root.result = vpn.routeFor(query.text,root.settings()) }
    }
    Txt { visible: !!text; text: root.result; size: 14; color: Theme.accent; Layout.fillWidth: true }
    Txt {
        Layout.fillWidth: true; size: 13; color: Theme.muted
        text: "Имя включает поддомены. Для точного имени используйте full:example.org. Маска *.example.org охватывает только поддомены.\n\nПриложения со своим защищённым DNS могут обойти правила по именам. После переподключения закройте старые соединения."
    }
    FileDialog {
        id: openFile
        title: "Добавить правила"
        nameFilters: ["Списки и QR-коды (*.json *.txt *.list *.png *.jpg *.jpeg)", "Все файлы (*)"]
        onAccepted: root.appendRules(vpn.importRules(selectedFile.toString()))
    }
    FileDialog {
        id: saveFile
        title: "Сохранить правила"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "json"
        onAccepted: vpn.run("exportRules", {url:selectedFile.toString(),routing:root.settings()})
    }
    Popup {
        id: groups
        objectName: "groups"
        parent: Overlay.overlay
        anchors.centerIn: parent; width: Math.min(448,parent.width - 26); height: Math.min(619, parent.height - 64)
        padding: 19; modal: true; focus: true
        background: Rectangle { radius: 23; color: Theme.surface; border.color: Theme.line }
        onOpened: { search.clear(); search.forceActiveFocus() }
        contentItem: ColumnLayout {
            spacing: 10
            RowLayout {
                Txt { text: "Группы GeoSite"; size: 20; weight: Font.DemiBold; Layout.fillWidth: true }
                UiButton { glyph: "x"; round: true; kind: "ghost"; text: "Закрыть"; onClicked: groups.close() }
            }
            Txt { text: vpn.groups.length + " групп  ·  v2fly  ·  " + vpn.info.geoVersion.slice(0,8); color: Theme.muted; size: 13 }
            Field { id: search; objectName: "searchGroups"; placeholderText: "YouTube, Google, category-ru…" }
            ListView {
                id: groupList
                Layout.fillWidth: true; Layout.fillHeight: true
                clip: true
                model: {
                    const first = ["youtube","google","category-ru","yandex","vk","telegram","github","category-games"]
                    const term = search.text.toLowerCase().trim()
                    const names = vpn.groups
                    if (term) return names.filter(x => x.includes(term))
                    return first.filter(x => names.includes(x)).concat(names.filter(x => !first.includes(x)))
                }
                onModelChanged: positionViewAtBeginning()
                ScrollBar.vertical: ScrollBar {}
                delegate: RowItem {
                    required property string modelData
                    width: ListView.view.width; text: modelData
                    glyph: "blocks"; trailing: root.rules.includes("geosite:" + text) ? "check" : "plus"
                    onClicked: { root.appendRules(["geosite:" + text]); groups.close() }
                }
                Txt { visible: !groupList.count; anchors.centerIn: parent; text: "Группа не найдена"; color: Theme.muted }
            }
        }
    }
}
