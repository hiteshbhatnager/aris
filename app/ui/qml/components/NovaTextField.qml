import QtQuick
import QtQuick.Controls
import ".."

TextField {
    id: root
    color: Theme.textPrimary
    placeholderTextColor: Theme.textDim
    font.family: Theme.fontFamily
    font.pixelSize: Theme.textSm
    selectionColor: Theme.accentSoft
    selectedTextColor: Theme.textPrimary
    leftPadding: 10
    rightPadding: 10
    topPadding: 7
    bottomPadding: 7
    implicitHeight: 34

    background: Rectangle {
        radius: Theme.rSm
        color: Theme.bgSecondary
        border.color: root.activeFocus ? Theme.accent : Theme.border
        border.width: 1
        Behavior on border.color { ColorAnimation { duration: Theme.animFast } }
    }
}
