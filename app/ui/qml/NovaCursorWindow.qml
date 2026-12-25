import QtQuick
import "."

Window {
    id: curWin
    required property var ctrl
    title: "NOVA Cursor"

    visible: ctrl.cursorActive
    width: 56
    height: 56
    x: Math.round(ctrl.cursorX - 8)
    y: Math.round(ctrl.cursorY - 6)
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    Behavior on x { enabled: !ctrl.reducedMotion && curWin.visible; NumberAnimation { duration: 42; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: !ctrl.reducedMotion && curWin.visible; NumberAnimation { duration: 42; easing.type: Easing.OutCubic } }

    // Subtle electric-blue ripple when NOVA clicks or scrolls
    Rectangle {
        visible: curWin.ctrl.cursorClicking
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.leftMargin: 1
        anchors.topMargin: 1
        width: 16
        height: 16
        radius: 8
        color: "#443B82F6"
        border.color: Theme.accentSecondary
        border.width: 1.5
    }

    Image {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.leftMargin: 3
        anchors.topMargin: 3
        width: 28
        height: 28
        source: Theme.iconsUrl + "nova_cursor.svg"
        sourceSize.width: 56
        sourceSize.height: 56
        smooth: true
    }
}
