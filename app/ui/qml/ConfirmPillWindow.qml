import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."
import "components"

Window {
    id: pillWin
    required property var ctrl
    title: "NOVA Confirm"

    readonly property bool shouldShow: ctrl.approvalPending
    visible: shouldShow
    width: Math.min(440, Math.max(290, row.implicitWidth + 24))
    height: 44
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus

    function positionNearWidget() {
        var scr = pillWin.screen || Qt.application.screens[0]
        if (!scr) return
        var sx = scr.virtualX !== undefined ? scr.virtualX : 0
        var sy = scr.virtualY !== undefined ? scr.virtualY : 0
        var sw = scr.desktopAvailableWidth || scr.width || 1280
        var sh = scr.desktopAvailableHeight || scr.height || 720
        if (ctrl.floatingVisible && ctrl.floatingWinWidth > 0 && ctrl.floatingWinY >= -4000) {
            var cx = Math.round(ctrl.floatingWinX + (ctrl.floatingWinWidth - pillWin.width) / 2)
            pillWin.x = Math.max(sx + 10, Math.min(sx + sw - pillWin.width - 10, cx))
            var aboveY = ctrl.floatingWinY - pillWin.height - 8
            pillWin.y = aboveY >= sy + 8 ? aboveY : Math.min(sy + sh - pillWin.height - 8, ctrl.floatingWinY + ctrl.floatingWinHeight + 8)
            return
        }
        pillWin.x = Math.round(sx + (sw - pillWin.width) / 2)
        pillWin.y = Math.round(sy + sh - pillWin.height - 96)
    }

    Connections {
        target: pillWin.ctrl
        function onFloatingBoundsChanged() {
            if (pillWin.shouldShow) pillWin.positionNearWidget()
        }
    }

    onShouldShowChanged: if (shouldShow) positionNearWidget()
    onWidthChanged: if (shouldShow) positionNearWidget()
    Component.onCompleted: positionNearWidget()

    Rectangle {
        anchors.fill: parent
        radius: 22
        color: Theme.bgSecondary
        border.color: Theme.warning
        border.width: 1.5

        RowLayout {
            id: row
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 8
            spacing: 8

            // Countdown badge
            Rectangle {
                width: 24; height: 24; radius: 12
                color: Theme.warningSoft
                border.color: Theme.warning
                border.width: 1
                Text {
                    anchors.centerIn: parent
                    text: ctrl.approvalRemainingS > 0 ? String(ctrl.approvalRemainingS) : "!"
                    color: Theme.warning
                    font.family: Theme.monoFamily
                    font.pixelSize: 11
                    font.weight: Font.Bold
                }
            }

            Text {
                Layout.maximumWidth: 210
                text: (ctrl.approvalReason || "Confirm action").replace(/\n/g, " ")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: 11
                font.weight: Font.Medium
                elide: Text.ElideRight
            }

            ActionButton {
                text: "Cancel"
                variant: "secondary"
                onClicked: ctrl.resolveApproval(false)
            }

            ActionButton {
                text: "Approve"
                variant: "primary"
                onClicked: ctrl.resolveApproval(true)
            }
        }
    }
}
