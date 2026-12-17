pragma Singleton
import QtQuick

QtObject {
    property bool light: false
    property bool motion: true
    readonly property color bg: light ? "#f4f4f6" : "#101012"
    readonly property color surface: light ? "#ffffff" : "#1e1e22"
    readonly property color raised: light ? "#eeeef2" : "#29292e"
    readonly property color hover: light ? "#e6e6eb" : "#34343a"
    readonly property color line: light ? "#dedee6" : "#35353c"
    readonly property color ink: light ? "#19191c" : "#fafafa"
    readonly property color muted: light ? "#606069" : "#aaaab4"
    readonly property color soft: light ? "#6c6c77" : "#92929d"
    readonly property color accent: light ? "#a34a0d" : "#feba78"
    readonly property color primary: "#fdbc7d"
    readonly property color tint: light ? "#ffeddd" : "#3a2c23"
    readonly property color good: light ? "#006b4b" : "#80dfba"
    readonly property color bad: light ? "#b1262d" : "#ff9290"
    readonly property string face: "Onest"
    readonly property int brisk: motion ? 155 : 0
}
