import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TextArea {
    id: root
    Layout.fillWidth: true; Layout.minimumHeight: 90
    padding: 14
    color: Theme.ink; placeholderTextColor: Theme.soft
    selectionColor: Theme.primary; selectedTextColor: "#291d14"
    wrapMode: TextEdit.Wrap; textFormat: TextEdit.PlainText
    font.family: Theme.face; font.pixelSize: 14
    selectByMouse: true
    Accessible.name: placeholderText
    background: Rectangle { color: Theme.surface; radius: 14; border.color: root.activeFocus ? Theme.accent : Theme.line }
}
