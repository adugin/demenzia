import QtQuick
import QtQuick.Layouts

Rectangle {
    default property alias content: column.data
    property int pad: 0
    property int gap: 0
    implicitHeight: column.implicitHeight + pad * 2
    Layout.fillWidth: true
    radius: 20
    color: Theme.surface
    border.color: Theme.light ? Theme.line : "#29292e"
    ColumnLayout {
        id: column
        width: parent.width - parent.pad * 2
        x: parent.pad; y: parent.pad
        spacing: parent.gap
    }
}
