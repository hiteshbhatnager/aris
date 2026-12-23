import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property string searchQuery: ""
    property bool confirmClear: false

    readonly property var filteredEntries: {
        var q = searchQuery.trim().toLowerCase()
        var out = []
        var items = ctrl.memoryItems
        for (var i = 0; i < items.length; i++) {
            var it = items[i]
            if (q && (it.key + " " + it.value).toLowerCase().indexOf(q) === -1) continue
            out.push(it)
        }
        return out
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s6
        spacing: Theme.s4

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2

            NovaTextField {
                Layout.fillWidth: true
                placeholderText: "Search active task context & memory…"
                onTextChanged: root.searchQuery = text
            }
            ActionButton {
                text: "Refresh"
                iconSource: Theme.iconsUrl + "refresh.svg"
                onClicked: root.ctrl.refreshMemory()
            }
            ActionButton {
                text: root.confirmClear ? "Confirm Clear" : "Clear Memory"
                variant: "danger"
                iconSource: Theme.iconsUrl + "trash.svg"
                onClicked: {
                    if (root.confirmClear) {
                        root.confirmClear = false
                        root.ctrl.clearMemory()
                    } else {
                        root.confirmClear = true
                    }
                }
            }
        }

        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: Theme.s2
            model: root.filteredEntries
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Card {
                required property var modelData
                width: ListView.view.width - 6
                padX: 14
                padY: 12

                RowLayout {
                    width: parent.width
                    spacing: 12

                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text {
                            text: modelData.key || ""
                            color: Theme.accentSecondary
                            font.family: Theme.monoFamily
                            font.pixelSize: Theme.textXs
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.value || ""
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textSm
                            wrapMode: Text.Wrap
                        }
                    }

                    IconBtn {
                        iconSource: Theme.iconsUrl + "x.svg"
                        btnSize: 28
                        iconSize: 13
                        baseColor: Theme.bgSecondary
                        onClicked: root.ctrl.deleteMemoryKey(modelData.key || "")
                    }
                }
            }
        }

        Text {
            visible: root.filteredEntries.length === 0
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: 40
            text: "No stored context entries. Credentials and private diagnostics are never shown here."
            color: Theme.textDim
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
        }
    }
}
