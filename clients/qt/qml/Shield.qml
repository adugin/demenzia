import QtQuick
import QtQuick.Layouts

ScreenPage {
    id: root
    objectName: "shieldPage"
    title: "Защита"
    back: false
    readonly property var status: vpn.info.shield
    readonly property bool ready: !!status.sources
    readonly property bool available: !!vpn.info.node.host && !vpn.live.locked && !vpn.live.busy
    property bool filtering: false
    property var chosen: []
    property bool showLists: false
    property bool ownRules: false
    function readState() {
        if (!ready) return
        filtering = status.enabled
        chosen = status.sources.filter(f => f.enabled).map(f => f.id)
        allow.text = status.allow.join("\n")
        block.text = status.block.join("\n")
    }
    function names(text) { return text.split(/[,\s]+/).filter(Boolean) }
    Component.onCompleted: readState()
    Connections {
        target: vpn
        function onFilterUpdated() { root.readState() }
    }
    Card {
        pad: 18; gap: 13
        RowLayout {
            Layout.fillWidth: true; spacing: 14
            Rectangle {
                implicitWidth: 46; implicitHeight: 46; radius: 14; color: Theme.tint
                Glyph { name: "shield-check"; color: Theme.accent; anchors.centerIn: parent; size: 26 }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Txt { text: "Блокировка рекламы"; weight: Font.DemiBold; size: 17; Layout.fillWidth: true }
                Txt { text: "AdGuard Home  ·  DNS на VPS"; color: Theme.muted; size: 13; Layout.fillWidth: true }
            }
        }
        Txt {
            size: 14; Layout.fillWidth: true; color: Theme.muted
            text: "Общие правила для устройств, которые используют DNS вашего VPN. Списки обновляются каждые 24 часа."
        }
        Divider { inset: 0 }
        RowLayout {
            Layout.fillWidth: true
            Txt { text: vpn.info.node.guest ? "Настройками управляет владелец сервера" : !root.ready ? "Запросите состояние по SSH" : root.status.enabled ? "Фильтрация включена" : "Фильтрация выключена"
                  color: !root.ready ? Theme.muted : root.status.enabled ? Theme.good : Theme.soft; Layout.fillWidth: true; size: 14; weight: Font.Medium }
            Glyph { name: "server"; color: Theme.muted; size: 18 }
        }
        Txt {
            visible: root.ready; color: Theme.muted; Layout.fillWidth: true; size: 13
            text: "Заблокировано за 24 часа  ·  " + (root.status.blocked || 0) + " из " + (root.status.queries || 0)
        }
    }
    Section { text: "Управление сервером"; visible: !vpn.info.node.guest }
    Auth { id: auth; action: "shield"; visible: vpn.info.capabilities.manage }
    UiButton {
        text: !vpn.info.node.host ? "Добавить сервер" : root.ready ? "Обновить состояние" : "Получить настройки"
        objectName: "getShield"; enabled: root.available || !vpn.info.node.host
        visible: !vpn.info.node.guest
        Layout.fillWidth: true; kind: root.ready ? "secondary" : "primary"
        onClicked: if (!vpn.info.node.host) Nav.push("Setup"); else auth.execute({action:"status"})
    }
    Card {
        visible: root.ready
        RowItem { text: "Фильтрация DNS"; glyph: "shield-check"; toggle: true; value: root.filtering; onClicked: root.filtering = !root.filtering }
        Divider {}
        RowItem {
            text: "Источники правил"; detail: root.chosen.length + " выбрано"; glyph: "list-filter"
            trailing: root.showLists ? "x" : "chevron-down"; onClicked: root.showLists = !root.showLists
        }
        Repeater {
            model: root.showLists ? root.status.sources || [] : []
            RowItem {
                required property var modelData
                text: modelData.name; toggle: true; value: root.chosen.includes(modelData.id)
                hint: (modelData.count || 0).toLocaleString(Qt.locale("ru_RU"),"f",0) + " правил" +
                      (modelData.updated && !modelData.updated.startsWith("0001") ? "  ·  " + modelData.updated.slice(0,10) : "")
                onClicked: root.chosen = value ? root.chosen.filter(x => x !== modelData.id) : root.chosen.concat([modelData.id])
            }
        }
        Divider {}
        RowItem { text: "Исключения и блокировки"; glyph: "globe"; trailing: root.ownRules ? "x" : "chevron-down"; onClicked: root.ownRules = !root.ownRules }
    }
    ColumnLayout {
        visible: root.ready && root.ownRules; Layout.fillWidth: true; spacing: 9
        Section { text: "Разрешить" }
        DomainBox { id: allow; placeholderText: "По одному домену в строке" }
        Section { text: "Заблокировать" }
        DomainBox { id: block; placeholderText: "По одному домену в строке" }
    }
    UiButton {
        visible: root.ready; text: "Применить для всех устройств"; Layout.fillWidth: true
        enabled: root.available
        onClicked: auth.execute({action:"set", enabled:root.filtering, sources:root.chosen,
                                 allow:root.names(allow.text), block:root.names(block.text)})
    }
    UiButton {
        visible: root.ready; text: "Обновить списки сейчас"; glyph: "refresh-cw"; kind: "secondary"
        enabled: root.available; Layout.fillWidth: true
        onClicked: auth.execute({action:"update"})
    }
    Section { text: "Проверить домен"; visible: root.ready }
    RowLayout {
        visible: root.ready; Layout.fillWidth: true
        Field { id: host; placeholderText: "Например, example.org" }
        UiButton { text: "Проверить"; enabled: root.available && !!host.text.trim(); kind: "secondary"; onClicked: auth.execute({action:"check",name:host.text.trim()}) }
    }
    Txt {
        property var verdict: vpn.info.domain
        Layout.fillWidth: true; size: 14; visible: !!verdict.name; wrapMode: Text.Wrap
        text: visible ? verdict.name + "  ·  " + (verdict.reason.startsWith("Filtered") ? "заблокирован" : "не заблокирован") +
              (verdict.rules.length ? "\n" + verdict.rules.join("\n") : "") : ""
    }
    Section { text: "YouTube и сайты" }
    Txt {
        Layout.fillWidth: true; size: 14; color: Theme.muted
        text: "DNS блокирует рекламные домены. Если реклама и видео идут с одного адреса, DNS не может разделить их. Для браузера добавьте фильтр контента. На телефоне со своим DNS блокировка VPN может не сработать."
    }
    Card {
        RowItem { text: "uBlock Origin"; hint: "Firefox"; glyph: "globe"; trailing: "external-link"; onClicked: vpn.run("link",{id:"firefox"}) }
        Divider {}
        RowItem { text: "uBlock Origin Lite"; hint: "Chrome и Chromium"; glyph: "globe"; trailing: "external-link"; onClicked: vpn.run("link",{id:"chrome"}) }
        Divider {}
        RowItem { text: "Каталог фильтров AdGuard"; glyph: "file-text"; trailing: "external-link"; onClicked: vpn.run("link",{id:"lists"}) }
    }
}
