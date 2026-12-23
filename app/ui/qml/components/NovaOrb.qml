import QtQuick
import ".."

Item {
    id: root
    property string stateName: "idle" // idle | listening | transcribing | thinking | observing | executing | speaking | recovering | error
    property real audioLevel: 0.0
    property bool reducedMotion: false
    property bool activeWindow: true

    readonly property bool isActive: stateName === "listening" || stateName === "transcribing" || stateName === "thinking" || stateName === "observing" || stateName === "executing" || stateName === "speaking" || stateName === "recovering"
    readonly property color accentColor: {
        if (stateName === "listening") return Theme.accentSecondary
        if (stateName === "executing" || stateName === "speaking") return Theme.success
        if (stateName === "observing") return Theme.accentSecondary
        if (stateName === "recovering") return Theme.warning
        if (stateName === "error") return Theme.error
        return Theme.accent
    }

    property real phase: 0.0
    readonly property real dynamicScale: {
        if (reducedMotion || !activeWindow) return 1.0
        if (stateName === "listening") return 1.0 + Math.min(0.18, audioLevel * 0.22) + 0.03 * Math.sin(phase)
        if (isActive) return 1.0 + 0.045 * Math.sin(phase)
        return 1.0
    }

    implicitWidth: 96
    implicitHeight: 96

    Timer {
        interval: 40
        repeat: true
        running: root.isActive && !root.reducedMotion && root.activeWindow && root.visible
        onTriggered: root.phase += 0.14
    }

    // Outer subtle halo ring (only strong during active states)
    Rectangle {
        anchors.centerIn: parent
        width: parent.width * 0.94 * root.dynamicScale
        height: width
        radius: width / 2
        color: "transparent"
        border.color: root.accentColor
        border.width: root.isActive ? 1.5 : 1
        opacity: root.isActive ? 0.34 : 0.14
        Behavior on opacity { NumberAnimation { duration: Theme.animPage } }
        Behavior on width { NumberAnimation { duration: 90 } }
    }

    // Inner orbital arc ring
    Canvas {
        id: arcCanvas
        anchors.fill: parent
        rotation: (!root.reducedMotion && root.activeWindow && (root.stateName === "thinking" || root.stateName === "transcribing" || root.stateName === "observing" || root.stateName === "recovering")) ? (root.phase * 48) % 360 : 0
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            var cx = width / 2, cy = height / 2
            var r = Math.min(width, height) * 0.40
            ctx.lineWidth = Math.max(1.5, width * 0.024)
            ctx.lineCap = "round"
            ctx.strokeStyle = root.accentColor
            ctx.globalAlpha = root.isActive ? 0.85 : 0.28
            ctx.beginPath()
            ctx.arc(cx, cy, r, -Math.PI * 0.65, -Math.PI * 0.10)
            ctx.stroke()
            ctx.globalAlpha = root.isActive ? 0.32 : 0.12
            ctx.beginPath()
            ctx.arc(cx, cy, r, Math.PI * 0.35, Math.PI * 0.90)
            ctx.stroke()
        }
        onWidthChanged: requestPaint()
        onHeightChanged: requestPaint()
        Connections {
            target: root
            function onStateNameChanged() { arcCanvas.requestPaint() }
        }
    }

    // Core dark sphere with NOVA geometric mark
    Rectangle {
        anchors.centerIn: parent
        width: parent.width * 0.68
        height: width
        radius: width / 2
        color: Theme.bgSecondary
        border.color: root.isActive ? root.accentColor : Theme.border
        border.width: root.isActive ? 1.5 : 1

        Behavior on border.color { ColorAnimation { duration: Theme.animPage } }

        Image {
            anchors.centerIn: parent
            width: parent.width * 0.62
            height: width
            source: Theme.iconsUrl + "nova_mark.svg"
            sourceSize.width: Math.round(width * 2)
            sourceSize.height: Math.round(height * 2)
            smooth: true
            opacity: root.stateName === "error" ? 0.65 : 1.0
        }
    }
}
