import QtQuick
import ".."

Rectangle {
    id: root
    property string text: ""
    property string variant: "secondary" // primary | secondary | danger | ghost
    property string iconSource: ""
    signal clicked()

    implicitHeight: 32
    implicitWidth: row.implicitWidth + 24
    radius: Theme.rSm
    color: {
        if (!enabled) return Theme.surface
        if (variant === "primary") return mouse.containsMouse ? Theme.accentHover : Theme.accent
        if (variant === "danger") return mouse.containsMouse ? "#3A1B20" : Theme.errorSoft
        if (variant === "ghost") return mouse.containsMouse ? Theme.surface : "transparent"
        return mouse.containsMouse ? Theme.surfaceHover : Theme.surfaceElevated
    }
    border.color: {
        if (activeFocus) return Theme.accentSecondary
        if (variant === "primary") return "transparent"
        if (variant === "danger") return Theme.error
        if (variant === "ghost") return "transparent"
        return Theme.border
    }
    border.width: variant === "primary" || variant === "ghost" ? (activeFocus ? 1 : 0) : 1
    activeFocusOnTab: true
    opacity: enabled ? 1.0 : 0.45

    Behavior on color { ColorAnimation { duration: Theme.animFast } }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        Image {
            visible: root.iconSource.length > 0
            anchors.verticalCenter: parent.verticalCenter
            width: 14
            height: 14
            source: root.iconSource
            sourceSize.width: 28
            sourceSize.height: 28
            smooth: true
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            color: variant === "primary" ? "#FFFFFF" : (variant === "danger" ? Theme.error : Theme.textPrimary)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
            font.weight: variant === "primary" ? Font.DemiBold : Font.Medium
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        onClicked: if (root.enabled) root.clicked()
    }

    Keys.onReturnPressed: if (root.enabled) root.clicked()
    Keys.onSpacePressed: if (root.enabled) root.clicked()
}
