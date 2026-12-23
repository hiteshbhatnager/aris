import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property string filterStatus: "all"
    property string searchQuery: ""

    readonly property var filteredItems: {
        var out = []
        var q = searchQuery.trim().toLowerCase()
        var list = ctrl.activityItems
        for (var i = 0; i < list.length; i++) {
            var it = list[i]
            if (filterStatus !== "all" && (it.status || "").toLowerCase() !== filterStatus) continue
            if (q && ((it.instruction || "").toLowerCase().indexOf(q) === -1 && (it.result || "").toLowerCase().indexOf(q) === -1)) continue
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
                placeholderText: "Search tasks or results…"
                onTextChanged: root.searchQuery = text
            }

            Repeater {
                model: ["all", "completed", "failed", "cancelled"]
                delegate: ActionButton {
                    required property string modelData
                    text: modelData.charAt(0).toUpperCase() + modelData.slice(1)
                    variant: root.filterStatus === modelData ? "primary" : "secondary"
                    onClicked: root.filterStatus = modelData
                }
            }
        }

        ListView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            spacing: Theme.s2
            model: root.filteredItems
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Card {
                required property var modelData
                width: ListView.view.width - 6
                padX: 14
                padY: 12

                ColumnLayout {
                    width: parent.width
                    spacing: 4

                    RowLayout {
                        Layout.fillWidth: true
                        Text {
                            Layout.fillWidth: true
                            text: modelData.instruction || ""
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textSm
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                        }
                        StatusPill {
                            text: modelData.status || "done"
                            dotColor: modelData.status === "failed" ? Theme.error : (modelData.status === "cancelled" ? Theme.warning : Theme.success)
                        }
                        Text {
                            text: modelData.time || ""
                            color: Theme.textDim
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXs
                        }
                    }

                    Text {
                        visible: Boolean(modelData.result)
                        Layout.fillWidth: true
                        text: modelData.result || ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        wrapMode: Text.Wrap
                    }
                }
            }
        }

        Text {
            visible: root.filteredItems.length === 0
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: 40
            text: "No activity recorded yet. Completed and cancelled tasks will appear here."
            color: Theme.textDim
            font.family: Theme.fontFamily
            font.pixelSize: Theme.textSm
        }
    }
}
