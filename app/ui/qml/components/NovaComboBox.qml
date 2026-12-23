import QtQuick
import QtQuick.Controls
import ".."

ComboBox {
    id: root
    implicitHeight: 34
    font.family: Theme.fontFamily
    font.pixelSize: Theme.textSm
    leftPadding: 10
    rightPadding: 28

    contentItem: Text {
        leftPadding: 0
        rightPadding: root.indicator.width + 6
        text: root.displayText
        font: root.font
        color: root.enabled ? Theme.textPrimary : Theme.textDim
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    indicator: Text {
        x: root.width - width - 10
        y: (root.height - height) / 2
        text: "▾"
        color: root.enabled ? Theme.textSecondary : Theme.textDim
        font.pixelSize: 12
    }

    background: Rectangle {
        radius: Theme.rSm
        color: root.enabled ? Theme.bgSecondary : Theme.surface
        border.color: root.activeFocus || root.popup.visible ? Theme.accent : Theme.border
        border.width: 1
    }

    delegate: ItemDelegate {
        required property var modelData
        required property int index
        width: root.width
        height: 32
        highlighted: root.highlightedIndex === index
        contentItem: Text {
            text: root.textRole ? (typeof modelData === "object" ? modelData[root.textRole] : modelData) : modelData
            color: highlighted ? "#FFFFFF" : Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            leftPadding: 10
        }
        background: Rectangle {
            color: highlighted ? Theme.accentSoft : "transparent"
            radius: 4
        }
    }

    popup: Popup {
        y: root.height + 4
        width: root.width
        implicitHeight: Math.min(260, contentItem.implicitHeight + 8)
        padding: 4
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: root.popup.visible ? root.delegateModel : null
            currentIndex: root.highlightedIndex
            ScrollIndicator.vertical: ScrollIndicator {}
        }
        background: Rectangle {
            color: Theme.surfaceElevated
            border.color: Theme.border
            border.width: 1
            radius: Theme.rMd
        }
    }
}
