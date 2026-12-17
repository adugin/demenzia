import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: root
    property string title
    property string intro
    property bool back: true
    default property alias content: column.data
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 0
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 75
            Layout.leftMargin: root.back ? 12 : 23
            Layout.rightMargin: 22
            spacing: 8
            UiButton { visible: root.back; glyph: "arrow-left"; text: "Назад"; kind: "ghost"; round: true; onClicked: Nav.pop() }
            Txt { text: root.title; Layout.fillWidth: true; size: root.back ? 21 : 25; weight: Font.DemiBold }
        }
        Flickable {
            id: view
            Layout.fillWidth: true; Layout.fillHeight: true
            contentWidth: width; contentHeight: column.implicitHeight + 32
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ColumnLayout {
                id: column
                x: 20; width: view.width - 40; spacing: 12
                Txt { text: root.intro; visible: !!text; size: 14; color: Theme.muted; Layout.fillWidth: true; Layout.bottomMargin: 3 }
            }
        }
    }
}
