import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

AbstractButton {
    id: root
    property bool active
    property bool locked
    property bool pending
    property bool danger: locked && !active && !pending
    readonly property color tone: danger ? Theme.bad : active || pending ? Theme.accent : Theme.ink
    hoverEnabled: true
    Accessible.name: text
    Accessible.description: "Управление подключением VPN"
    scale: Theme.motion && down ? 0.97 : Theme.motion && hovered && enabled ? 1.02 : 1
    Behavior on scale { NumberAnimation { duration: Theme.brisk; easing.type: Easing.OutCubic } }
    HoverHandler { cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    background: Item {
        Canvas {
            id: halo
            width: parent.width * 1.78; height: width
            anchors.centerIn: parent
            property color tone: root.tone
            property bool dark: !Theme.light
            property bool strong: root.active || root.pending || root.hovered
            onToneChanged: requestPaint()
            onDarkChanged: requestPaint()
            onStrongChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                let r = width / 2
                let color = Qt.rgba(tone.r, tone.g, tone.b, 0)
                let light = Qt.rgba(tone.r, tone.g, tone.b, strong ? 0.18 : dark ? 0.065 : 0.052)
                let g = ctx.createRadialGradient(r,r,0,r,r,r)
                g.addColorStop(0.36, color)
                g.addColorStop(0.555, light)
                g.addColorStop(0.965, color)
                ctx.fillStyle = g
                ctx.fillRect(0,0,width,height)
                for (let n = 0; n < 72; n++) {
                    let angle = n * Math.PI / 36
                    let a = r * 0.658, b = a + (n % 6 === 0 ? 6 : 2.4)
                    ctx.beginPath()
                    ctx.strokeStyle = Qt.rgba(tone.r, tone.g, tone.b, n % 6 === 0 ? .40 : .21)
                    ctx.lineWidth = n % 6 === 0 ? 1.6 : 1
                    ctx.moveTo(r+a*Math.cos(angle),r+a*Math.sin(angle))
                    ctx.lineTo(r+b*Math.cos(angle),r+b*Math.sin(angle))
                    ctx.stroke()
                }
            }
        }
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: root.active ? (Theme.light ? "#ffefda" : "#271f1b") : (Theme.light ? "#ffffff" : "#1a1a1e")
            border.color: root.pending ? Theme.line : root.tone
            border.width: root.active || root.visualFocus ? 3 : 2
            Behavior on color { ColorAnimation { duration: Theme.brisk } }
            Rectangle {
                anchors.fill: parent; anchors.margins: 7; radius: width / 2
                color: "transparent"
                border.color: Qt.alpha(root.tone, root.active ? 0.23 : 0.085)
            }
        }
        Canvas {
            id: spinner
            anchors.fill: parent
            visible: root.pending
            onVisibleChanged: if (visible) requestPaint()
            onPaint: {
                let c = getContext("2d"); c.reset()
                c.lineWidth = 3; c.lineCap = "round"; c.strokeStyle = Theme.accent
                c.beginPath(); c.arc(width/2,height/2,width/2 - 2,-1.55,1.9); c.stroke()
            }
            RotationAnimator on rotation { running: spinner.visible && Theme.motion; from: 0; to: 360; loops: Animation.Infinite; duration: 1300 }
        }
    }
    contentItem: Item {
        Column {
            anchors.centerIn: parent; spacing: 12
            Glyph { anchors.horizontalCenter: parent.horizontalCenter; name: root.danger ? "shield-alert" : "power"; size: root.width * .222; color: root.tone }
            Txt { text: root.text; size: root.width < 195 ? 15 : 17; weight: Font.DemiBold; color: root.tone; anchors.horizontalCenter: parent.horizontalCenter }
        }
    }
}
