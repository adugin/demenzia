import QtQuick
import QtQuick.Layouts

Rectangle {
    property int inset: 60
    Layout.fillWidth: true
    Layout.leftMargin: inset
    Layout.rightMargin: 16
    implicitHeight: 1
    color: Theme.line
}
