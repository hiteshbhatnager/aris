import QtQuick
import ".."

Row {
    id: root
    property string stateName: "idle"
    property real audioLevel: 0.0
    property bool reducedMotion: false
    property int barCount: 9

    spacing: 3
    height: 20

    readonly property bool isListening: stateName === "listening"
    readonly property bool isBusy: stateName === "thinking" || stateName === "transcribing" || stateName === "executing"
    readonly property color barColor: isListening ? Theme.accentSecondary : (isBusy ? Theme.accent : Theme.textDim)

    property real phase: 0.0
    Timer {
        interval: 60
        repeat: true
        running: (root.isListening || root.isBusy) && !root.reducedMotion && root.visible
        onTriggered: root.phase += 0.35
    }

    Repeater {
        model: root.barCount
        delegate: Rectangle {
            required property int index
            anchors.verticalCenter: parent.verticalCenter
            width: 3
            radius: 1.5
            color: root.barColor
            height: {
                if (root.reducedMotion) return 4
                var dist = Math.abs(index - (root.barCount - 1) / 2) / ((root.barCount - 1) / 2)
                var envelope = 1.0 - dist * 0.55
                if (root.isListening) {
                    var amp = Math.max(0.18, Math.min(1.0, root.audioLevel))
                    var wave = 0.65 + 0.35 * Math.sin(root.phase + index * 0.85)
                    return Math.max(4, Math.round(root.height * envelope * amp * wave))
                }
                if (root.isBusy) {
                    return Math.max(4, Math.round(4 + 8 * envelope * (0.5 + 0.5 * Math.sin(root.phase + index * 0.7))))
                }
                return 3
            }
            Behavior on height { NumberAnimation { duration: 75 } }
            Behavior on color { ColorAnimation { duration: Theme.animFast } }
        }
    }
}
