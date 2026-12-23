import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property bool activeWindow: true

    readonly property bool hasMessages: ctrl.messages.length > 0

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s6
        spacing: Theme.s4

        // Main conversation / empty state area
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            // Empty / AI-first welcome state
            Item {
                visible: !root.hasMessages
                anchors.fill: parent

                ColumnLayout {
                    anchors.centerIn: parent
                    width: Math.min(parent.width, 620)
                    spacing: Theme.s4

                    NovaOrb {
                        Layout.alignment: Qt.AlignHCenter
                        width: 96
                        height: 96
                        stateName: root.ctrl.orbState
                        audioLevel: root.ctrl.audioLevel
                        reducedMotion: root.ctrl.reducedMotion
                        activeWindow: root.activeWindow
                    }

                    ColumnLayout {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 4
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: "Good to see you — NOVA"
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXl
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: "Intelligence in motion. Type or speak in English, Hindi, or Hinglish."
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textSm
                        }
                    }

                    // Active provider / model & mode status row
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        radius: Theme.rPill
                        color: Theme.surface
                        border.color: Theme.border
                        border.width: 1
                        implicitHeight: 30
                        implicitWidth: metaRow.implicitWidth + 24

                        Row {
                            id: metaRow
                            anchors.centerIn: parent
                            spacing: 10
                            Text {
                                text: root.ctrl.activeModelSummary
                                color: Theme.accentSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                font.weight: Font.Medium
                            }
                            Text { text: "·"; color: Theme.textDim; font.pixelSize: Theme.textXs }
                            Text {
                                text: root.ctrl.interactionMode === "voice_agent" ? "Voice Agent" : "Subtitle Mode"
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                            }
                            Text { text: "·"; color: Theme.textDim; font.pixelSize: Theme.textXs }
                            Text {
                                text: root.ctrl.micStatusText
                                color: root.ctrl.micActive ? Theme.accentSecondary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                            }
                        }
                    }

                    // Clean 2x2 suggestion cards
                    GridLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.s2
                        columns: 2
                        rowSpacing: Theme.s2
                        columnSpacing: Theme.s2

                        Repeater {
                            model: [
                                { title: "Explain my screen", sub: "Inspect active app & visible state", cmd: "Look at my screen and tell me what app is open." },
                                { title: "Open YouTube", sub: "Reuse existing tab or launch YouTube", cmd: "open youtube" },
                                { title: "System info", sub: "Check battery, memory & network", cmd: "system info" },
                                { title: "Minimize window", sub: "Clear the active window out of view", cmd: "minimize window" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: 62
                                radius: Theme.rMd
                                color: qaMouse.containsMouse ? Theme.surfaceElevated : Theme.surface
                                border.color: qaMouse.containsMouse ? Theme.borderFocus : Theme.border
                                border.width: 1
                                Behavior on color { ColorAnimation { duration: Theme.animFast } }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.margins: 14
                                    spacing: 2
                                    Text {
                                        text: modelData.title
                                        color: qaMouse.containsMouse ? Theme.accentSecondary : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.textSm
                                        font.weight: Font.DemiBold
                                    }
                                    Text {
                                        text: modelData.sub
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Theme.textXs
                                        elide: Text.ElideRight
                                        width: parent.width
                                    }
                                }
                                MouseArea {
                                    id: qaMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: root.ctrl.submitCommand(modelData.cmd)
                                }
                            }
                        }
                    }
                }
            }

            // Conversation list
            ListView {
                id: feedList
                visible: root.hasMessages
                anchors.fill: parent
                clip: true
                spacing: Theme.s3
                model: root.ctrl.messages
                onCountChanged: Qt.callLater(function() { positionViewAtEnd() })
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                delegate: Rectangle {
                    required property var modelData
                    width: feedList.width - 8
                    radius: Theme.rMd
                    color: modelData.role === "user" ? Theme.accentSoft : (modelData.kind === "error" ? Theme.errorSoft : Theme.surface)
                    border.color: modelData.role === "user" ? Theme.borderFocus : (modelData.kind === "error" ? Theme.error : Theme.border)
                    border.width: 1
                    implicitHeight: msgCol.implicitHeight + 24

                    Column {
                        id: msgCol
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        anchors.margins: 12
                        spacing: 6

                        RowLayout {
                            width: parent.width
                            Text {
                                text: modelData.sender || (modelData.role === "user" ? "You" : "NOVA")
                                color: modelData.kind === "error" ? Theme.error : (modelData.role === "user" ? Theme.accentSecondary : Theme.textSecondary)
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                font.weight: Font.DemiBold
                            }
                            Text {
                                text: modelData.time || ""
                                color: Theme.textDim
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                            }
                            Item { Layout.fillWidth: true }
                            IconBtn {
                                visible: modelData.role !== "user"
                                iconSource: Theme.iconsUrl + "copy.svg"
                                btnSize: 24
                                iconSize: 12
                                baseColor: "transparent"
                                strokeColor: "transparent"
                                onClicked: root.ctrl.copyText(modelData.body || "")
                            }
                        }

                        Text {
                            width: parent.width
                            text: modelData.body || ""
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textBase
                            wrapMode: Text.Wrap
                            textFormat: Text.PlainText
                        }

                        Text {
                            visible: Boolean(modelData.detail && modelData.detail.length > 0)
                            width: parent.width
                            text: modelData.detail || ""
                            color: Theme.textDim
                            font.family: Theme.monoFamily
                            font.pixelSize: Theme.textXs
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }

        // Pending approval banner (shown only when safety guard requests confirmation)
        Rectangle {
            visible: root.ctrl.approvalPending
            Layout.fillWidth: true
            radius: Theme.rMd
            color: Theme.warningSoft
            border.color: Theme.warning
            border.width: 1
            implicitHeight: apprRow.implicitHeight + 18

            RowLayout {
                id: apprRow
                anchors.fill: parent
                anchors.margins: 10
                spacing: 10

                Image {
                    source: Theme.iconsUrl + "shield.svg"
                    width: 16; height: 16
                    sourceSize.width: 32; sourceSize.height: 32
                }
                Text {
                    Layout.fillWidth: true
                    text: root.ctrl.approvalReason
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textSm
                    wrapMode: Text.Wrap
                }
                ActionButton {
                    text: "Cancel"
                    variant: "secondary"
                    onClicked: root.ctrl.resolveApproval(false)
                }
                ActionButton {
                    text: "Approve"
                    variant: "primary"
                    onClicked: root.ctrl.resolveApproval(true)
                }
            }
        }

        // Live status + waveform bar
        RowLayout {
            Layout.fillWidth: true
            spacing: 10

            AudioWaveform {
                stateName: root.ctrl.orbState
                audioLevel: root.ctrl.audioLevel
                reducedMotion: root.ctrl.reducedMotion
            }
            Text {
                Layout.fillWidth: true
                text: root.ctrl.statusDetail
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textXs
                elide: Text.ElideRight
            }
            ActionButton {
                visible: root.ctrl.isBusy || root.ctrl.micActive
                text: "Stop"
                variant: "danger"
                iconSource: Theme.iconsUrl + "stop.svg"
                onClicked: root.ctrl.stopAll()
            }
        }

        // Command composer
        Rectangle {
            Layout.fillWidth: true
            radius: Theme.rLg
            color: Theme.surface
            border.color: composerInput.activeFocus ? Theme.accent : Theme.border
            border.width: 1
            implicitHeight: 56

            Behavior on border.color { ColorAnimation { duration: Theme.animFast } }

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 10
                spacing: 8

                TextField {
                    id: composerInput
                    Layout.fillWidth: true
                    placeholderText: "Ask NOVA anything or give a Windows command…"
                    placeholderTextColor: Theme.textDim
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textBase
                    background: Item {}
                    onAccepted: {
                        var t = text.trim()
                        if (t.length > 0) {
                            text = ""
                            root.ctrl.submitCommand(t)
                        }
                    }
                }

                IconBtn {
                    iconSource: Theme.iconsUrl + "eye.svg"
                    btnSize: 34
                    iconSize: 15
                    circular: true
                    baseColor: root.ctrl.screenViewing ? Theme.accentSoft : Theme.bgSecondary
                    strokeColor: root.ctrl.screenViewing ? Theme.accent : Theme.border
                    onClicked: root.ctrl.submitCommand("Look at my screen and tell me what app is open.")
                }

                IconBtn {
                    iconSource: root.ctrl.micActive ? Theme.iconsUrl + "x.svg" : Theme.iconsUrl + "mic.svg"
                    btnSize: 36
                    iconSize: 16
                    circular: true
                    baseColor: root.ctrl.micActive ? Theme.accent : Theme.bgSecondary
                    hoverColor: root.ctrl.micActive ? Theme.accentHover : Theme.surfaceHover
                    strokeColor: root.ctrl.micActive ? Theme.accent : Theme.border
                    onClicked: root.ctrl.toggleVoice()
                }

                IconBtn {
                    iconSource: Theme.iconsUrl + "send.svg"
                    btnSize: 36
                    iconSize: 16
                    circular: true
                    baseColor: Theme.accent
                    hoverColor: Theme.accentHover
                    strokeColor: Theme.accent
                    onClicked: {
                        var t = composerInput.text.trim()
                        if (t.length > 0) {
                            composerInput.text = ""
                            root.ctrl.submitCommand(t)
                        }
                    }
                }
            }
        }
    }
}
