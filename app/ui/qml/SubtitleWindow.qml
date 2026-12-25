import QtQuick
import "."

Window {
    id: subWin
    required property var ctrl
    title: "NOVA Subtitles"

    readonly property string activeText: subWin.ctrl.widgetCaption.length > 0
        ? subWin.ctrl.widgetCaption
        : (subWin.ctrl.showSubtitleOverlay ? subWin.ctrl.subtitleText : "")
    readonly property bool shouldShow: activeText.length > 0

    visible: shouldShow
    width: Math.min(340, Math.max(84, txt.implicitWidth + 22))
    height: txt.implicitHeight + 10
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    function positionNearWidget() {
        var scr = subWin.screen || Qt.application.screens[0]
        if (!scr) return
        var sx = scr.virtualX !== undefined ? scr.virtualX : 0
        var sy = scr.virtualY !== undefined ? scr.virtualY : 0
        var sw = scr.desktopAvailableWidth || scr.width || 1280
        var sh = scr.desktopAvailableHeight || scr.height || 720
        if (subWin.ctrl.floatingVisible && subWin.ctrl.floatingWinWidth > 0 && subWin.ctrl.floatingWinY >= -4000) {
            var cx = Math.round(subWin.ctrl.floatingWinX + (subWin.ctrl.floatingWinWidth - subWin.width) / 2)
            subWin.x = Math.max(sx + 8, Math.min(sx + sw - subWin.width - 8, cx))
            var belowY = subWin.ctrl.floatingWinY + subWin.ctrl.floatingWinHeight + 6
            if (belowY + subWin.height <= sy + sh - 8) {
                subWin.y = belowY
            } else {
                subWin.y = Math.max(sy + 8, subWin.ctrl.floatingWinY - subWin.height - 6)
            }
            return
        }
        subWin.x = Math.round(sx + (sw - subWin.width) / 2)
        subWin.y = Math.round(sy + sh - subWin.height - 84)
    }

    Connections {
        target: subWin.ctrl
        function onFloatingBoundsChanged() {
            if (subWin.shouldShow) subWin.positionNearWidget()
        }
    }

    onWidthChanged: if (shouldShow) positionNearWidget()
    onHeightChanged: if (shouldShow) positionNearWidget()
    onShouldShowChanged: if (shouldShow) positionNearWidget()
    Component.onCompleted: positionNearWidget()

    Rectangle {
        anchors.fill: parent
        radius: 10
        color: "#E80E131D"
        border.color: subWin.ctrl.widgetCaption.length > 0 ? "#4D60A5FA" : Theme.border
        border.width: 1

        Text {
            id: txt
            anchors.centerIn: parent
            width: Math.min(318, implicitWidth)
            text: subWin.activeText
            color: "#F1F5F9"
            font.family: Theme.fontFamily
            font.pixelSize: 11
            font.weight: Font.Medium
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
        }
    }
}
