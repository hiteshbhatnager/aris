import QtQuick
import QtQuick.Layouts
import "."
import "components"

Window {
    id: win
    required property var ctrl
    title: "NOVA Floating"
    width: 420
    height: 86
    minimumWidth: 360
    minimumHeight: 74
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
    color: "transparent"
    visible: ctrl.floatingVisible

    Rectangle {
        anchors.fill: parent
        radius: 18
        color: Theme.bgSecondary
        border.color: Theme.border
        border.width: 1
        opacity: 0.96

        // Drag surface
        MouseArea {
            anchors.fill: parent
            property point lastPos
            onPressed: function(mouse) { lastPos = Qt.point(mouse.x, mouse.y) }
            onPositionChanged: function(mouse) {
                if (pressed) {
                    win.x += mouse.x - lastPos.x
                    win.y += mouse.y - lastPos.y
                }
            }
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 12
            anchors.rightMargin: 12
            spacing: 10

            NovaOrb {
                width: 44
                height: 44
                stateName: win.ctrl.orbState
                audioLevel: win.ctrl.audioLevel
                reducedMotion: win.ctrl.reducedMotion
                activeWindow: win.visible
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2

                RowLayout {
                    spacing: 8
                    Text {
                        text: win.ctrl.statusTitle
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        font.weight: Font.DemiBold
                    }
                    AudioWaveform {
                        barCount: 7
                        height: 14
                        stateName: win.ctrl.orbState
                        audioLevel: win.ctrl.audioLevel
                        reducedMotion: win.ctrl.reducedMotion
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: win.ctrl.subtitleText.length > 0 ? win.ctrl.subtitleText : win.ctrl.statusDetail
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textXs
                    elide: Text.ElideRight
                }
            }

            IconBtn {
                iconSource: win.ctrl.micActive ? Theme.iconsUrl + "x.svg" : Theme.iconsUrl + "mic.svg"
                btnSize: 32
                iconSize: 15
                circular: true
                baseColor: win.ctrl.micActive ? Theme.accent : Theme.surfaceElevated
                strokeColor: win.ctrl.micActive ? Theme.accent : Theme.border
                onClicked: win.ctrl.toggleVoice()
            }
            IconBtn {
                visible: win.ctrl.isBusy || win.ctrl.micActive
                iconSource: Theme.iconsUrl + "stop.svg"
                btnSize: 32
                iconSize: 14
                circular: true
                baseColor: Theme.errorSoft
                strokeColor: Theme.error
                onClicked: win.ctrl.stopAll()
            }
            IconBtn {
                iconSource: Theme.iconsUrl + "expand.svg"
                btnSize: 30
                iconSize: 13
                circular: true
                baseColor: Theme.surface
                strokeColor: Theme.border
                onClicked: win.ctrl.requestShowMain()
            }
        }
    }
}
