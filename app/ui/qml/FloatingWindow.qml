import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."
import "components"

Window {
    id: win
    required property var ctrl
    title: "NOVA Floating"

    readonly property bool isActive: ctrl.micActive
        || ctrl.isBusy
        || ctrl.orbState === "listening"
        || ctrl.orbState === "thinking"
        || ctrl.orbState === "transcribing"
        || ctrl.orbState === "executing"
        || ctrl.orbState === "speaking"
        || ctrl.orbState === "error"
    readonly property bool isError: ctrl.orbState === "error"
    readonly property bool isListening: ctrl.orbState === "listening"

    // Exact compact dimensions without reserving invisible screen space around the widget
    width: isActive ? 140 : 48
    height: isActive ? 44 : 48
    minimumWidth: 48
    minimumHeight: 44
    maximumWidth: 140
    maximumHeight: 48

    Behavior on width { enabled: !ctrl.reducedMotion; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
    Behavior on height { enabled: !ctrl.reducedMotion; NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }

    // Always-on-top tool window that NEVER steals keyboard focus from active apps
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    visible: ctrl.floatingVisible
    onClosing: function(close) {
        if (!win.ctrl.forceExit) {
            close.accepted = false
            win.ctrl.setFloatingVisible(false)
        }
    }

    function clampAndPosition() {
        var scr = win.screen || Qt.application.screens[0]
        if (!scr) return
        var sx = scr.virtualX !== undefined ? scr.virtualX : 0
        var sy = scr.virtualY !== undefined ? scr.virtualY : 0
        var sw = scr.desktopAvailableWidth || scr.width || 1280
        var sh = scr.desktopAvailableHeight || scr.height || 720
        if (ctrl.floatingX >= 0 && ctrl.floatingY >= 0) {
            win.x = Math.max(sx, Math.min(ctrl.floatingX, sx + sw - 48))
            win.y = Math.max(sy, Math.min(ctrl.floatingY, sy + sh - 48))
        } else {
            win.x = Math.round(sx + sw - win.width - 28)
            win.y = Math.round(sy + sh - win.height - 64)
        }
    }

    onXChanged: win.ctrl.updateFloatingBounds(win.x, win.y, win.width, win.height)
    onYChanged: win.ctrl.updateFloatingBounds(win.x, win.y, win.width, win.height)
    onWidthChanged: win.ctrl.updateFloatingBounds(win.x, win.y, win.width, win.height)
    onHeightChanged: win.ctrl.updateFloatingBounds(win.x, win.y, win.width, win.height)
    Component.onCompleted: {
        clampAndPosition()
        win.ctrl.updateFloatingBounds(win.x, win.y, win.width, win.height)
    }

    Rectangle {
        id: capsule
        anchors.fill: parent
        radius: height / 2
        color: Theme.bgSecondary
        border.color: win.isError ? Theme.error : (win.isListening ? Theme.accent : Theme.border)
        border.width: (win.isListening || win.isError) ? 1.5 : 1
        opacity: 0.96

        Behavior on border.color { ColorAnimation { duration: Theme.animFast } }

        // Drag anywhere on the widget; click toggles mic or cancels active execution
        MouseArea {
            id: dragArea
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton
            cursorShape: Qt.PointingHandCursor
            property point pressGlobal: Qt.point(0, 0)
            property point startWin: Qt.point(0, 0)
            property bool dragged: false

            onPressed: function(mouse) {
                pressGlobal = mapToGlobal(mouse.x, mouse.y)
                startWin = Qt.point(win.x, win.y)
                dragged = false
            }
            onPositionChanged: function(mouse) {
                if (!pressed) return
                var g = mapToGlobal(mouse.x, mouse.y)
                var dx = g.x - pressGlobal.x
                var dy = g.y - pressGlobal.y
                if (!dragged && (Math.abs(dx) > 4 || Math.abs(dy) > 4)) {
                    dragged = true
                }
                if (dragged) {
                    win.x = startWin.x + dx
                    win.y = startWin.y + dy
                }
            }
            onReleased: function() {
                if (dragged) {
                    win.ctrl.setFloatingPos(win.x, win.y)
                } else {
                    if (win.ctrl.isBusy && !win.ctrl.micActive) {
                        win.ctrl.stopAll()
                    } else {
                        win.ctrl.toggleVoice()
                    }
                }
            }

            ToolTip.visible: win.isError && dragArea.containsMouse && win.ctrl.statusDetail.length > 0
            ToolTip.text: win.ctrl.statusDetail
            ToolTip.delay: 150
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: win.isActive ? 6 : 0
            anchors.rightMargin: win.isActive ? 12 : 0
            spacing: win.isActive ? 10 : 0

            // Microphone button
            Rectangle {
                Layout.alignment: Qt.AlignVCenter | (win.isActive ? Qt.AlignLeft : Qt.AlignHCenter)
                width: win.isActive ? 32 : 34
                height: win.isActive ? 32 : 34
                radius: height / 2
                color: win.isError
                    ? Theme.errorSoft
                    : (win.isListening ? Theme.accent : (dragArea.containsMouse ? Theme.surfaceHover : Theme.surfaceElevated))

                Behavior on color { ColorAnimation { duration: Theme.animFast } }

                Image {
                    anchors.centerIn: parent
                    width: 16
                    height: 16
                    source: Theme.iconsUrl + (win.ctrl.micMuted && !win.isListening ? "mic-off.svg" : "mic.svg")
                    sourceSize.width: 32
                    sourceSize.height: 32
                    smooth: true
                }
            }

            // Dynamic audio waveform (hidden when idle)
            AudioWaveform {
                visible: win.isActive
                Layout.fillWidth: true
                Layout.preferredHeight: 22
                Layout.alignment: Qt.AlignVCenter
                barCount: 8
                stateName: win.ctrl.orbState
                audioLevel: win.ctrl.audioLevel
                reducedMotion: win.ctrl.reducedMotion
            }
        }
    }
}
