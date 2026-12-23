import QtQuick
import ".."

Rectangle {
    id: root
    property string iconSource: ""
    property color iconColor: Theme.textPrimary
    property color baseColor: Theme.surface
    property color hoverColor: Theme.surfaceHover
    property color strokeColor: Theme.border
    property int btnSize: 32
    property int iconSize: 15
    property bool circular: false
    property string tooltipText: ""

    signal clicked()

    width: btnSize
    height: btnSize
    radius: circular ? btnSize / 2 : Theme.rSm
    color: mouse.containsMouse ? hoverColor : baseColor
    border.color: activeFocus ? Theme.accent : strokeColor
    border.width: 1
    activeFocusOnTab: true

    Behavior on color { ColorAnimation { duration: Theme.animFast } }

    Image {
        anchors.centerIn: parent
        width: root.iconSize
        height: root.iconSize
        source: root.iconSource
        sourceSize.width: root.iconSize * 2
        sourceSize.height: root.iconSize * 2
        smooth: true
        opacity: root.enabled ? (mouse.pressed ? 0.72 : 1.0) : 0.4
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
