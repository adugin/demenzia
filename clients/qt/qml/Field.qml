import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

TextField {
    id: root
    implicitHeight: 51
    Layout.fillWidth: true
    leftPadding: 15
    rightPadding: 14
    selectByMouse: true
    color: Theme.ink
    placeholderTextColor: Theme.soft
    selectionColor: Theme.primary
    selectedTextColor: "#271b12"
    font.family: Theme.face
    font.pixelSize: 15
    Accessible.name: placeholderText
    background: Rectangle {
        radius: 14
        color: Theme.surface
        border.color: root.activeFocus ? Theme.accent : Theme.line
        border.width: root.activeFocus ? 2 : 1
    }
}
