import QtQuick
import ".."

Rectangle {
    id: root
    property string text: "Ready"
    property color dotColor: Theme.success
    property color bgColor: Theme.surface
    property color borderColor: Theme.border

    radius: Theme.rPill
    color: bgColor
    border.color: borderColor
    border.width: 1
    implicitHeight: 26
    implicitWidth: row.implicitWidth + 18

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 6

        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            width: 6
            height: 6
            radius: 3
            color: root.dotColor
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: root.text
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textXs
            font.weight: Font.Medium
        }
    }
}
