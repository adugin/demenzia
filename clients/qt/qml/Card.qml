import QtQuick
import QtQuick.Layouts

Rectangle {
    id: card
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
        width: card.width - card.pad * 2
        x: card.pad; y: card.pad
        spacing: card.gap
    }
}
