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
    readonly property var execModes: [
        { id: "dry_run", label: "Dry-run" },
        { id: "background", label: "Background" },
        { id: "drive", label: "Drive" },
        { id: "guide", label: "Guide" }
    ]

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s6
        spacing: Theme.s3

        // Top compact mode + scope bar when conversation is open (or clear guides button)
        RowLayout {
            visible: root.hasMessages || root.ctrl.screenAnnotations.length > 0
            Layout.fillWidth: true
            spacing: Theme.s2

            Rectangle {
                radius: Theme.rPill
                color: Theme.surface
                border.color: Theme.border
                border.width: 1
                implicitHeight: 30
                implicitWidth: modeRowActive.implicitWidth + 8

                Row {
                    id: modeRowActive
                    anchors.centerIn: parent
                    spacing: 2
                    Repeater {
                        model: root.execModes
                        delegate: Rectangle {
                            required property var modelData
                            readonly property bool disabled: modelData.id === "drive" && !root.ctrl.driveAllowed
                            readonly property bool selected: root.ctrl.executionMode === modelData.id
                            width: lblActive.implicitWidth + 16
                            height: 24
                            radius: Theme.rPill
                            color: selected ? Theme.accent : (mAreaActive.containsMouse && !disabled ? Theme.surfaceHover : "transparent")
                            opacity: disabled ? 0.45 : 1.0
                            Text {
                                id: lblActive
                                anchors.centerIn: parent
                                text: modelData.label
                                color: selected ? "#FFFFFF" : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                font.weight: selected ? Font.DemiBold : Font.Normal
                            }
                            MouseArea {
                                id: mAreaActive
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: disabled ? Qt.ForbiddenCursor : Qt.PointingHandCursor
                                onClicked: if (!disabled) root.ctrl.setExecutionMode(modelData.id)
                            }
                        }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                text: root.ctrl.disclosureSummary
                color: Theme.textDim
                font.family: Theme.fontFamily
                font.pixelSize: Theme.textXs
                elide: Text.ElideRight
            }

            ActionButton {
                visible: root.ctrl.screenAnnotations.length > 0
                text: "Clear Guides"
                variant: "secondary"
                iconSource: Theme.iconsUrl + "x.svg"
                onClicked: root.ctrl.clearAnnotations()
            }
        }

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
                    width: Math.min(parent.width, 650)
                    spacing: Theme.s3

                    NovaOrb {
                        Layout.alignment: Qt.AlignHCenter
                        width: 88
                        height: 88
                        stateName: root.ctrl.orbState
                        audioLevel: root.ctrl.audioLevel
                        reducedMotion: root.ctrl.reducedMotion
                        activeWindow: root.activeWindow
                    }

                    ColumnLayout {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 3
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

                    // Active provider / model, mode & mic status strip
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter
                        radius: Theme.rPill
                        color: Theme.surface
                        border.color: Theme.border
                        border.width: 1
                        implicitHeight: 28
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

                    // 4 Execution Modes selector (Dry-run | Background | Drive | Guide)
                    ColumnLayout {
                        Layout.alignment: Qt.AlignHCenter
                        spacing: 4

                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            radius: Theme.rPill
                            color: Theme.bgSecondary
                            border.color: Theme.border
                            border.width: 1
                            implicitHeight: 32
                            implicitWidth: modeRowWelcome.implicitWidth + 8

                            Row {
                                id: modeRowWelcome
                                anchors.centerIn: parent
                                spacing: 3
                                Repeater {
                                    model: root.execModes
                                    delegate: Rectangle {
                                        required property var modelData
                                        readonly property bool disabled: modelData.id === "drive" && !root.ctrl.driveAllowed
                                        readonly property bool selected: root.ctrl.executionMode === modelData.id
                                        width: lblW.implicitWidth + 22
                                        height: 24
                                        radius: Theme.rPill
                                        color: selected ? Theme.accent : (mwMouse.containsMouse && !disabled ? Theme.surfaceHover : "transparent")
                                        opacity: disabled ? 0.45 : 1.0
                                        Text {
                                            id: lblW
                                            anchors.centerIn: parent
                                            text: modelData.label
                                            color: selected ? "#FFFFFF" : Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.textXs
                                            font.weight: selected ? Font.DemiBold : Font.Normal
                                        }
                                        MouseArea {
                                            id: mwMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: disabled ? Qt.ForbiddenCursor : Qt.PointingHandCursor
                                            onClicked: if (!disabled) root.ctrl.setExecutionMode(modelData.id)
                                        }
                                    }
                                }
                            }
                        }

                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            text: root.ctrl.executionModeNote
                            color: Theme.textDim
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXs
                        }
                    }

                    // Plain first-run disclosure notice (transparent data scope + 1-click Private mode switch)
                    Rectangle {
                        visible: !root.ctrl.disclosureAccepted
                        Layout.fillWidth: true
                        radius: Theme.rMd
                        color: Theme.surfaceElevated
                        border.color: Theme.borderFocus
                        border.width: 1
                        implicitHeight: discRow.implicitHeight + 16

                        RowLayout {
                            id: discRow
                            anchors.fill: parent
                            anchors.margins: 10
                            spacing: 10
                            Text {
                                Layout.fillWidth: true
                                text: "Privacy notice: " + root.ctrl.disclosureSummary + ". Password windows are automatically protected."
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                wrapMode: Text.Wrap
                            }
                            ActionButton {
                                text: root.ctrl.captureScope === "app" ? "Full Screen" : "Use Private Mode"
                                variant: "secondary"
                                onClicked: root.ctrl.setPref("capture_scope", root.ctrl.captureScope === "app" ? "screen" : "app")
                            }
                            ActionButton {
                                text: "I Understand"
                                variant: "primary"
                                onClicked: root.ctrl.acceptDisclosure()
                            }
                        }
                    }

                    // Clean 2x2 suggestion cards
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: Theme.s2
                        columnSpacing: Theme.s2

                        Repeater {
                            model: [
                                { title: "Explain my screen", sub: "Inspect active app & visible controls", cmd: "Look at my screen and tell me what app is open." },
                                { title: "See it work first (Dry-run)", sub: "Zero-key safe preview test on screen", cmd: "__dry_demo__" },
                                { title: "Guide me on screen", sub: "Draws visual arrows & steps without clicking", cmd: "__guide_demo__" },
                                { title: "Open YouTube", sub: "Reuse existing tab or launch YouTube", cmd: "open youtube" }
                            ]
                            delegate: Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                implicitHeight: 58
                                radius: Theme.rMd
                                color: qaMouse.containsMouse ? Theme.surfaceElevated : Theme.surface
                                border.color: qaMouse.containsMouse ? Theme.borderFocus : Theme.border
                                border.width: 1
                                Behavior on color { ColorAnimation { duration: Theme.animFast } }

                                Column {
                                    anchors.verticalCenter: parent.verticalCenter
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.margins: 12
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
                                    onClicked: {
                                        if (modelData.cmd === "__dry_demo__") {
                                            root.ctrl.runQuickDryRunDemo()
                                        } else if (modelData.cmd === "__guide_demo__") {
                                            root.ctrl.setExecutionMode("guide")
                                            root.ctrl.submitCommand("Explain what is on my screen and highlight key controls with annotate_screen.")
                                        } else {
                                            root.ctrl.submitCommand(modelData.cmd)
                                        }
                                    }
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
                            spacing: 6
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
                            ActionButton {
                                visible: modelData.role !== "user" && modelData.kind === "error"
                                text: "Copy Report"
                                variant: "secondary"
                                onClicked: root.ctrl.copySanitizedDiagnostics()
                            }
                            ActionButton {
                                visible: modelData.role !== "user" && modelData.kind !== "error" && (modelData.body || "").length > 0
                                text: "Insert"
                                variant: "secondary"
                                onClicked: root.ctrl.insertAnswerText(modelData.body || "")
                            }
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

        // Live "Now" step card while a task is executing
        Rectangle {
            visible: root.ctrl.nowTaskActive
            Layout.fillWidth: true
            radius: Theme.rMd
            color: Theme.surfaceElevated
            border.color: Theme.borderFocus
            border.width: 1
            implicitHeight: nowCol.implicitHeight + 16

            ColumnLayout {
                id: nowCol
                anchors.fill: parent
                anchors.margins: 8
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    Rectangle { width: 7; height: 7; radius: 3.5; color: Theme.accent }
                    Text {
                        Layout.fillWidth: true
                        text: "Now · " + (root.ctrl.nowTaskTitle || "Working")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text {
                        text: root.ctrl.nowTaskElapsedText
                        color: Theme.accentSecondary
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.textXs
                    }
                }
            }
        }

        // Pending approval banner (with live countdown timer, never auto-approves)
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
                    text: root.ctrl.approvalReason + (root.ctrl.approvalRemainingS > 0 ? ("  (auto-cancels in " + root.ctrl.approvalRemainingS + " s)") : "")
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
                text: root.ctrl.statusDetail + "  ·  Esc ×2 stops"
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
            implicitHeight: 54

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
