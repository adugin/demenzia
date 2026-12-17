import QtQuick
import QtQuick.Layouts
import QtQuick.Controls

ScreenPage {
    title: "Диагностика"
    intro: "Локальная проверка служб, интерфейса и маршрута управления. Без отправки отчёта в интернет."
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
    UiButton { text: "Проверить"; glyph: "refresh-cw"; Layout.fillWidth: true; onClicked: vpn.run("diagnose",{}) }
    UiButton { text: "Копировать отчёт"; glyph: "copy"; kind: "secondary"; enabled: !!vpn.info.diagnostic; Layout.fillWidth: true; onClicked: { report.selectAll(); report.copy(); report.deselect(); Nav.message("Отчёт скопирован",false) } }
    Txt { color: Theme.muted; size: 13; Layout.fillWidth: true; text: "Журнал состояний хранится только в памяти текущего окна. Проверьте отчёт перед передачей другим людям." }
}
