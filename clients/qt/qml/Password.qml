import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Field {
    id: root
    property bool reveal: false
    placeholderText: "Пароль SSH"
    echoMode: reveal ? TextInput.Normal : TextInput.Password
    inputMethodHints: Qt.ImhHiddenText | Qt.ImhNoPredictiveText | Qt.ImhSensitiveData
    rightPadding: 48
    UiButton {
        anchors.right: parent.right; anchors.rightMargin: 5; anchors.verticalCenter: parent.verticalCenter
        text: root.reveal ? "Скрыть пароль" : "Показать пароль"; kind: "ghost"; round: true
        glyph: root.reveal ? "eye-off" : "eye"
        onClicked: root.reveal = !root.reveal
    }
}
