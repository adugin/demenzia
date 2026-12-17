import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

ScreenPage {
    id: root
    title: "Копия настроек"
    intro: "Серверы, выбор протоколов и маршруты хранятся в зашифрованном файле. Закрытые ключи, пароль SSH и настройки рабочего стола не экспортируются."
    Card {
        pad: 17; gap: 10
        Txt { text: "Восстановление доступа"; weight: Font.DemiBold; size: 16; Layout.fillWidth: true }
        Txt { text: "Восстановление использует сохранённые на устройстве ключи. На новом устройстве потребуется отдельная регистрация. Потерянный пароль копии восстановить нельзя."; size: 14; color: Theme.muted; Layout.fillWidth: true }
    }
    Section { text: "Пароль копии" }
    Password { id: password; objectName: "backupPassword"; placeholderText: "Не менее 12 знаков" }
    Password { id: repeat; placeholderText: "Повторите для создания копии" }
    UiButton { text: "Создать копию"; glyph: "download"; Layout.fillWidth: true; enabled: password.text.length >= 12 && password.text === repeat.text; onClicked: save.open() }
    UiButton { text: "Восстановить из файла"; glyph: "file-key-2"; kind: "secondary"; Layout.fillWidth: true; enabled: !vpn.live.locked && password.text.length >= 12; onClicked: restore.open() }
    FileDialog {
        id: save; title: "Сохранить копию"
        fileMode: FileDialog.SaveFile; defaultSuffix: "dmz"
        onAccepted: { vpn.run("backup",{url:selectedFile.toString(),password:password.text}); password.clear(); repeat.clear() }
    }
    FileDialog {
        id: restore; title: "Загрузить копию"
        onAccepted: overwrite.open()
    }
    Popup {
        id: overwrite; parent: Overlay.overlay; anchors.centerIn: parent; width: Math.min(396,parent.width-30)
        padding: 20; modal: true; background: Rectangle { radius: 20; color: Theme.surface; border.color: Theme.line }
        contentItem: ColumnLayout {
            spacing: 14
            Txt { text: "Заменить текущие настройки?"; weight: Font.DemiBold; size: 18; Layout.fillWidth: true }
            Txt { text: "Текущий список серверов и правила маршрутизации будут заменены данными из копии."; color: Theme.muted; Layout.fillWidth: true }
            UiButton { text: "Восстановить"; Layout.fillWidth: true; onClicked: { overwrite.close(); vpn.run("restore",{url:restore.selectedFile.toString(),password:password.text}); password.clear(); repeat.clear() } }
            UiButton { text: "Отмена"; kind: "secondary"; Layout.fillWidth: true; onClicked: overwrite.close() }
        }
    }
}
