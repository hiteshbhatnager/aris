import QtQuick
import "."

Window {
    id: subWin
    required property var ctrl
    title: "NOVA Subtitles"

    readonly property bool shouldShow: ctrl.showSubtitleOverlay && ctrl.subtitleText.length > 0

    visible: shouldShow
    width: Math.min(540, Math.max(200, txt.implicitWidth + 32))
    height: txt.implicitHeight + 16
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    function positionBottom() {
        var scr = subWin.screen || Qt.application.screens[0]
        if (!scr) return
        var sx = scr.virtualX !== undefined ? scr.virtualX : 0
        var sy = scr.virtualY !== undefined ? scr.virtualY : 0
        var sw = scr.desktopAvailableWidth || scr.width || 1280
        var sh = scr.desktopAvailableHeight || scr.height || 720
        subWin.x = Math.round(sx + (sw - subWin.width) / 2)
        subWin.y = Math.round(sy + sh - subWin.height - 84)
    }

    onWidthChanged: positionBottom()
    onShouldShowChanged: if (shouldShow) positionBottom()
    Component.onCompleted: positionBottom()

    Rectangle {
        anchors.fill: parent
        radius: 14
        color: "#E6101620"
        border.color: Theme.border
        border.width: 1

        Text {
            id: txt
            anchors.centerIn: parent
            width: Math.min(508, implicitWidth)
            text: subWin.ctrl.subtitleText
            color: "#F8FAFC"
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
            font.weight: Font.Medium
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
        }
    }
}
