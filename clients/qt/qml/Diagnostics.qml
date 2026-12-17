import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ScreenPage {
    id: root
    readonly property var result: vpn.info.egress
    property bool reveal: false
    title: "Диагностика"
    Component.onDestruction: if (typeof vpn !== "undefined" && vpn) vpn.clearEgress()
    Section { text: "Адрес выхода" }
    Card {
        pad: 16; gap: 10
        Txt {
            text: "По кнопке ниже клиент выполнит HTTPS-запрос к api.ipify.org. Сервис увидит исходящий IPv4. Результат останется в этом окне."
            size: 14; Layout.fillWidth: true; color: Theme.muted
        }
        RowItem {
            objectName: "ipResult"; visible: !!root.result.address
            text: root.reveal ? root.result.address || "" : "Адрес скрыт"
            hint: "ipify  ·  " + (root.result.time || "")
            trailing: root.reveal ? "eye-off" : "eye"
            glyph: "globe"; onClicked: root.reveal = !root.reveal
        }
        Txt {
            objectName: "ipVerdict"; visible: !!root.result.address; weight: Font.Medium; size: 15
            Layout.fillWidth: true; color: root.result.matches && root.result.connected ? Theme.good : Theme.accent
            text: !vpn.info.node.host ? "Публичный IPv4 получен"
                  : root.result.matches ? "Адрес совпадает с выбранным VPS" : "Адрес отличается от выбранного VPS"
        }
        UiButton {
            objectName: "checkEgress"; text: root.result.address ? "Проверить ещё раз" : "Проверить внешний IPv4"
            Layout.fillWidth: true; enabled: !vpn.live.busy && ["off","on"].includes(vpn.live.state)
            onClicked: { root.reveal = !vpn.info.prefs.hideIp; vpn.run("egress",{}) }
        }
        Txt {
            visible: !!root.result.address; Layout.fillWidth: true; size: 13; color: Theme.muted
            text: "Проверен только этот запрос. Для других сайтов и программ маршрут может отличаться из-за исключений или NAT. DNS проверяется отдельно."
        }
    }
    Section { text: "Локальный отчёт" }
    Card {
        pad: 17; gap: 12
        Txt { text: vpn.live.text; color: vpn.live.connected ? Theme.good : Theme.ink; size: 18; weight: Font.DemiBold; Layout.fillWidth: true }
        TextEdit {
            id: report
            Layout.fillWidth: true
            wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
            font.family: Theme.face; font.pixelSize: 14; color: Theme.muted
            readOnly: true; selectByMouse: true
            text: vpn.info.diagnostic || "Нажмите «Проверить», чтобы получить отчёт."
        }
    }
    UiButton { text: "Проверить службы"; glyph: "refresh-cw"; Layout.fillWidth: true; onClicked: vpn.run("diagnose",{}) }
    UiButton { text: "Копировать отчёт"; glyph: "copy"; kind: "secondary"; enabled: !!vpn.info.diagnostic; Layout.fillWidth: true; onClicked: { report.selectAll(); report.copy(); report.deselect(); Nav.message("Отчёт скопирован",false) } }
    Txt { color: Theme.muted; size: 13; Layout.fillWidth: true; text: "Журнал состояний хранится только в памяти текущего окна. Проверьте отчёт перед передачей другим людям." }
}
