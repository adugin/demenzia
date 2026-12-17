import QtQuick
import QtQuick.Controls.impl

Item {
    id: root
    property string name
    property real size: 22
    property color color: Theme.ink
    implicitWidth: size
    implicitHeight: size
    IconImage {
        anchors.fill: parent
        sourceSize: Qt.size(root.size * 2, root.size * 2)
        source: root.name ? "qrc:/icons/" + root.name + ".svg" : ""
        color: root.color
        smooth: true
        mipmap: true
    }
}
