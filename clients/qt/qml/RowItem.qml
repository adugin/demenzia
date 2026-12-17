import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AbstractButton {
    id: root
    property string glyph
    property string hint
    property string detail
    property string trailing: "chevron-right"
    property color ink: Theme.ink
    property color iconColor: Theme.muted
    property bool tile: false
    property bool toggle: false
    property bool value: false
    implicitHeight: Math.max(hint ? 72 : 58, labels.implicitHeight + 24)
    Layout.fillWidth: true
    hoverEnabled: true
    Accessible.name: [text, hint, detail, toggle ? (value ? "Включено" : "Выключено") : ""].filter(Boolean).join(". ")
    Accessible.role: toggle ? Accessible.CheckBox : Accessible.Button
    Accessible.checked: value
    background: Rectangle {
        radius: 17
        color: root.hovered || root.down ? Theme.raised : "transparent"
        border.width: 2; border.color: root.visualFocus ? Theme.accent : "transparent"
    }
    contentItem: RowLayout {
        spacing: 13
        Item { implicitWidth: 4 }
        Rectangle {
            visible: !!root.glyph
            implicitWidth: root.tile ? 40 : 24
            implicitHeight: implicitWidth
            radius: 13
            color: root.tile ? Theme.raised : "transparent"
            Glyph { anchors.centerIn: parent; name: root.glyph; color: root.iconColor; size: root.tile ? 22 : 21 }
        }
        ColumnLayout {
            id: labels
            Layout.fillWidth: true
            spacing: 3
            Txt { text: root.text; weight: Font.Medium; color: root.ink; size: root.tile ? 16 : 15; Layout.fillWidth: true; wrapMode: Text.Wrap }
            Txt { visible: !!text; text: root.hint; color: Theme.muted; size: 13; Layout.fillWidth: true; wrapMode: Text.Wrap }
        }
        Txt {
            visible: !!text; text: root.detail; color: Theme.muted; size: 14
            Layout.maximumWidth: root.width * 0.4
            elide: Text.ElideRight; maximumLineCount: 1
        }
        Rectangle {
            visible: root.toggle
            implicitWidth: 43; implicitHeight: 25; radius: 13
            color: root.value ? Theme.primary : (Theme.light ? "#acacba" : "#4e4e58")
            Rectangle {
                color: root.value ? "#271b12" : "white"
                width: 19; height: 19; radius: 10; y: 3
                x: root.value ? 21 : 3
                Behavior on x { NumberAnimation { duration: Theme.brisk; easing.type: Easing.OutCubic } }
            }
        }
        Glyph {
            visible: !!root.trailing && !root.toggle
            name: root.trailing; size: 18; color: name === "check" ? Theme.accent : Theme.soft
        }
        Item { implicitWidth: 4 }
    }
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
}
