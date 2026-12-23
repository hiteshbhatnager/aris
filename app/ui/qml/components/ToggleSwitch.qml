import QtQuick
import ".."

Item {
    id: root
    property bool checked: false
    property string label: ""
    property string description: ""
    signal toggled(bool checked)

    implicitHeight: description.length > 0 ? 44 : 28
    width: parent ? parent.width : 280

    Column {
        anchors.left: parent.left
        anchors.right: track.left
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2

        Text {
            text: root.label
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
            elide: Text.ElideRight
            width: parent.width
        }
        Text {
            visible: root.description.length > 0
            text: root.description
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textXs
            elide: Text.ElideRight
            width: parent.width
        }
    }

    Rectangle {
        id: track
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        width: 38
        height: 20
        radius: 10
        color: root.checked ? Theme.accent : Theme.surfaceElevated
        border.color: root.checked ? Theme.accent : Theme.border
        border.width: 1

        Behavior on color { ColorAnimation { duration: Theme.animFast } }

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            x: root.checked ? parent.width - width - 3 : 3
            width: 14
            height: 14
            radius: 7
            color: "#FFFFFF"
            Behavior on x { NumberAnimation { duration: Theme.animFast; easing.type: Easing.OutCubic } }
        }
    }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            root.checked = !root.checked
            root.toggled(root.checked)
        }
    }
}
