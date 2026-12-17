import QtQuick

Text {
    property int size: 15
    property int weight: Font.Normal
    color: Theme.ink
    font.family: Theme.face
    font.pixelSize: size
    font.weight: weight
    renderType: Text.QtRendering
    textFormat: Text.PlainText
    wrapMode: Text.WordWrap
    lineHeight: 1.09
}
