import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AbstractButton {
    id: root
    property string glyph
    property string kind: "primary"
    property bool round: false
    property color accent: kind === "danger" ? Theme.bad : kind === "primary" ? "#271b12" : kind === "accent" ? Theme.accent : Theme.ink
    implicitHeight: round ? 42 : 50
    implicitWidth: round ? implicitHeight : label.implicitWidth + 34
    opacity: enabled ? 1 : 0.74
    hoverEnabled: true
    scale: down && Theme.motion ? 0.975 : 1
    Accessible.name: text
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    background: Rectangle {
        radius: root.round ? height / 2 : 15
        color: !root.enabled ? Theme.raised : root.kind === "primary" ? (root.hovered ? "#ffcf9e" : Theme.primary)
             : root.hovered || root.down ? Theme.hover : root.kind === "ghost" ? "transparent"
             : root.kind === "accent" ? Theme.tint : Theme.raised
        border.color: root.visualFocus ? Theme.accent : "transparent"
        border.width: 2
        Behavior on color { ColorAnimation { duration: Theme.brisk } }
    }
    contentItem: Item {
        Row {
            id: label
            anchors.centerIn: parent
            spacing: 9
            Glyph { visible: !!root.glyph; name: root.glyph; size: root.round ? 21 : 19; color: root.enabled ? root.accent : Theme.muted; anchors.verticalCenter: parent.verticalCenter }
            Txt { visible: !root.round; text: root.text; color: root.enabled ? root.accent : Theme.muted; size: 15; weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    ToolTip.visible: round && hovered
    ToolTip.delay: 650
    ToolTip.text: text
}
