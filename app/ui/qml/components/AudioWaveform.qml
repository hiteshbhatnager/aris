import QtQuick
import ".."

Row {
    id: root
    property string stateName: "idle"
    property real audioLevel: 0.0
    property bool reducedMotion: false
    property int barCount: 9
    property int waveHeight: 22

    spacing: 4
    height: waveHeight

    readonly property bool isListening: stateName === "listening"
    readonly property bool isThinking: stateName === "thinking" || stateName === "transcribing"
    readonly property bool isExecuting: stateName === "executing"
    readonly property bool isSpeaking: stateName === "speaking"
    readonly property bool isError: stateName === "error"
    readonly property bool isAnimating: isListening || isThinking || isExecuting || isSpeaking
    readonly property color barColor: isError ? Theme.error : (isListening || isSpeaking ? Theme.accentSecondary : (isThinking || isExecuting ? Theme.accent : Theme.textDim))

    property real phase: 0.0
    Timer {
        interval: 60
        repeat: true
        running: root.isAnimating && !root.reducedMotion && root.visible
        onTriggered: root.phase += (root.isThinking ? 0.25 : 0.35)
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
                if (root.isError) return 4
                var dist = Math.abs(index - (root.barCount - 1) / 2) / ((root.barCount - 1) / 2)
                var envelope = 1.0 - dist * 0.55
                if (root.isListening || root.isSpeaking) {
                    var amp = Math.max(0.18, Math.min(1.0, root.audioLevel > 0.02 ? root.audioLevel : (root.isSpeaking ? 0.52 : 0.18)))
                    var wave = 0.65 + 0.35 * Math.sin(root.phase + index * 0.85)
                    return Math.max(4, Math.round(root.waveHeight * envelope * amp * wave))
                }
                if (root.isThinking) {
                    var pulse = 0.5 + 0.5 * Math.sin(root.phase - index * 0.65)
                    return Math.max(3, Math.round(3 + 5 * pulse))
                }
                if (root.isExecuting) {
                    var prog = 0.5 + 0.5 * Math.sin(root.phase * 1.15 + index * 0.7)
                    return Math.max(4, Math.round(4 + 9 * envelope * prog))
                }
                return 3
            }
            Behavior on height { NumberAnimation { duration: 75 } }
            Behavior on color { ColorAnimation { duration: Theme.animFast } }
        }
    }
}
