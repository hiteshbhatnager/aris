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
    property int selectedRow: 0

    readonly property var filteredItems: {
        var out = []
        var q = searchQuery.trim().toLowerCase()
        var list = ctrl.activityItems
        for (var i = 0; i < list.length; i++) {
            var it = list[i]
            if (filterStatus !== "all" && (it.status || "").toLowerCase() !== filterStatus) continue
            if (q && ((it.instruction || "").toLowerCase().indexOf(q) === -1 && (it.result || "").toLowerCase().indexOf(q) === -1)) continue
            out.push({ item: it, rawIndex: i })
        }
        return out
    }

    readonly property var activeEntry: {
        if (filteredItems.length === 0) return null
        var idx = Math.max(0, Math.min(selectedRow, filteredItems.length - 1))
        return filteredItems[idx]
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
                onTextChanged: {
                    root.searchQuery = text
                    root.selectedRow = 0
                }
            }

            Repeater {
                model: ["all", "completed", "failed", "cancelled", "ignored"]
                delegate: ActionButton {
                    required property string modelData
                    text: modelData.charAt(0).toUpperCase() + modelData.slice(1)
                    variant: root.filterStatus === modelData ? "primary" : "secondary"
                    onClicked: {
                        root.filterStatus = modelData
                        root.selectedRow = 0
                    }
                }
            }
        }

        // Split master/detail view when non-empty
        RowLayout {
            visible: root.filteredItems.length > 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.s3

            ListView {
                Layout.preferredWidth: root.width > 740 ? Math.round(parent.width * 0.44) : parent.width
                Layout.fillWidth: root.width <= 740
                Layout.fillHeight: true
                clip: true
                spacing: Theme.s2
                model: root.filteredItems
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                delegate: Card {
                    required property var modelData
                    required property int index
                    readonly property var it: modelData.item
                    readonly property bool selected: index === root.selectedRow
                    width: ListView.view.width - 6
                    padX: 12
                    padY: 10
                    color: selected ? Theme.surfaceElevated : Theme.surface
                    border.color: selected ? Theme.borderFocus : Theme.border

                    ColumnLayout {
                        width: parent.width
                        spacing: 3

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: it.instruction || ""
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textSm
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            StatusPill {
                                text: it.status || "done"
                                dotColor: it.status === "failed" ? Theme.error : (it.status === "cancelled" || it.status === "ignored" ? Theme.warning : Theme.success)
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                text: it.time || ""
                                color: Theme.textDim
                                font.family: Theme.monoFamily
                                font.pixelSize: Theme.textXs
                            }
                            Item { Layout.fillWidth: true }
                            Text {
                                visible: (it.duration_s || 0) > 0
                                text: Number(it.duration_s || 0).toFixed(2) + " s"
                                color: Theme.textSecondary
                                font.family: Theme.monoFamily
                                font.pixelSize: Theme.textXs
                            }
                        }
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.selectedRow = index
                    }
                }
            }

            // Detail inspector pane (Stage timings, steps, Replay in Dry-run, Copy Log)
            Card {
                visible: root.width > 740 && root.activeEntry !== null
                Layout.fillWidth: true
                Layout.fillHeight: true
                padX: 16
                padY: 14

                readonly property var det: root.activeEntry ? root.activeEntry.item : null
                readonly property var tmap: (det && det.timings) ? det.timings : ({})

                ColumnLayout {
                    width: parent.width
                    height: parent.height
                    spacing: Theme.s3

                    Text {
                        Layout.fillWidth: true
                        text: parent.parent.det ? (parent.parent.det.instruction || "") : ""
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textMd
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }

                    // Stage clock breakdown bar
                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        visible: Boolean(parent.parent.tmap && parent.parent.tmap.total_ms)

                        Repeater {
                            model: [
                                { lbl: "See", key: "see_ms" },
                                { lbl: "AI", key: "ai_ms" },
                                { lbl: "Exec", key: "exec_ms" },
                                { lbl: "Total", key: "total_ms" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                radius: Theme.rSm
                                color: Theme.bgSecondary
                                border.color: Theme.border
                                border.width: 1
                                implicitHeight: 24
                                implicitWidth: cTxt.implicitWidth + 14
                                Text {
                                    id: cTxt
                                    anchors.centerIn: parent
                                    readonly property var v: parent.parent.parent.tmap ? parent.parent.tmap[modelData.key] : 0
                                    text: modelData.lbl + ": " + (v ? (Math.round(v) + " ms") : "-")
                                    color: Theme.textSecondary
                                    font.family: Theme.monoFamily
                                    font.pixelSize: Theme.textXs
                                }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: parent.parent.det ? (parent.parent.det.result || "") : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textSm
                        wrapMode: Text.Wrap
                    }

                    ListView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        spacing: 4
                        model: parent.parent.det ? (parent.parent.det.steps || []) : []
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: ListView.view.width - 4
                            radius: Theme.rSm
                            color: Theme.bgSecondary
                            border.color: Theme.border
                            border.width: 1
                            implicitHeight: stepCol.implicitHeight + 12

                            Column {
                                id: stepCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: 8
                                spacing: 2
                                Text {
                                    text: (index + 1) + ". " + (modelData.tool || "")
                                    color: Theme.accentSecondary
                                    font.family: Theme.monoFamily
                                    font.pixelSize: Theme.textXs
                                    font.weight: Font.DemiBold
                                }
                                Text {
                                    width: parent.width
                                    text: modelData.result || ""
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.textXs
                                    wrapMode: Text.Wrap
                                }
                            }
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s2

                        ActionButton {
                            text: "Replay in Dry-run"
                            variant: "primary"
                            enabled: Boolean(parent.parent.det && !parent.parent.det.redacted && !root.ctrl.isBusy)
                            onClicked: if (parent.parent.det) root.ctrl.replayInDryRun(parent.parent.det.instruction || "")
                        }
                        ActionButton {
                            text: "Copy Log"
                            variant: "secondary"
                            iconSource: Theme.iconsUrl + "copy.svg"
                            onClicked: if (root.activeEntry) root.ctrl.copyTaskLog(root.activeEntry.rawIndex)
                        }
                        Item { Layout.fillWidth: true }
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
