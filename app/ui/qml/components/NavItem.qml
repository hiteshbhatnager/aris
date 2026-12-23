import QtQuick
import ".."

Rectangle {
    id: root
    property string label: ""
    property string iconSource: ""
    property bool active: false
    property bool collapsed: false

    signal clicked()

    width: parent ? parent.width : 190
    height: 36
    radius: Theme.rSm
    color: active ? Theme.surfaceElevated : (mouse.containsMouse ? Theme.surface : "transparent")
    border.color: active ? Theme.border : "transparent"
    border.width: active ? 1 : 0
    activeFocusOnTab: true

    Behavior on color { ColorAnimation { duration: Theme.animFast } }

    Rectangle {
        visible: root.active
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        width: 3
        height: 18
        radius: 1.5
        color: Theme.accent
    }

    Row {
        anchors.verticalCenter: parent.verticalCenter
        anchors.left: parent.left
        anchors.leftMargin: root.collapsed ? (root.width - 16) / 2 : 12
        spacing: 10

        Image {
            anchors.verticalCenter: parent.verticalCenter
            width: 16
            height: 16
            source: root.iconSource
            sourceSize.width: 32
            sourceSize.height: 32
            smooth: true
            opacity: root.active ? 1.0 : (mouse.containsMouse ? 0.92 : 0.65)
        }
        Text {
            visible: !root.collapsed
            anchors.verticalCenter: parent.verticalCenter
            text: root.label
            color: root.active ? Theme.textPrimary : (mouse.containsMouse ? Theme.textPrimary : Theme.textSecondary)
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
            font.weight: root.active ? Font.DemiBold : Font.Normal
        }
    }

    MouseArea {
        id: mouse
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
