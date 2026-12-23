import QtQuick
import ".."

Rectangle {
    default property alias contentData: inner.data
    property int padX: Theme.s4
    property int padY: Theme.s4
    property bool elevated: false

    radius: Theme.rMd
    color: elevated ? Theme.surfaceElevated : Theme.surface
    border.color: Theme.border
    border.width: 1
    implicitHeight: inner.implicitHeight + padY * 2

    Item {
        id: inner
        anchors.fill: parent
        anchors.leftMargin: padX
        anchors.rightMargin: padX
        anchors.topMargin: padY
        anchors.bottomMargin: padY
        implicitHeight: childrenRect.height
    }
}
