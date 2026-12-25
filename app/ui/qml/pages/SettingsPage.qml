import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property string category: "general"
    property string noteAppInput: ""
    property string noteTextInput: ""
    property string copiedNotice: ""

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s6
        spacing: Theme.s4

        // Category tabs (responsive wrapping across compact windows)
        Flow {
            Layout.fillWidth: true
            spacing: Theme.s2

            Repeater {
                model: [
                    { id: "general", label: "General" },
                    { id: "voice", label: "Voice" },
                    { id: "automation", label: "Automation" },
                    { id: "safety", label: "Safety" },
                    { id: "privacy", label: "Privacy" },
                    { id: "shortcuts", label: "Shortcuts" },
                    { id: "about", label: "About" }
                ]
                delegate: ActionButton {
                    required property var modelData
                    text: modelData.label
                    variant: root.category === modelData.id ? "primary" : "secondary"
                    onClicked: {
                        root.category = modelData.id
                        if (modelData.id === "privacy") root.ctrl.refreshAppNotes()
                    }
                }
            }
        }

        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentWidth: availableWidth

            ColumnLayout {
                width: parent.width - 6
                spacing: Theme.s3

                // ── General ──
                Card {
                    visible: root.category === "general"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Execution mode"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Flow {
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                Repeater {
                                    model: [
                                        { id: "dry_run", label: "Dry-run" },
                                        { id: "background", label: "Background" },
                                        { id: "drive", label: "Drive" },
                                        { id: "guide", label: "Guide" }
                                    ]
                                    delegate: ActionButton {
                                        required property var modelData
                                        text: modelData.label
                                        enabled: modelData.id !== "drive" || root.ctrl.driveAllowed
                                        variant: root.ctrl.executionMode === modelData.id ? "primary" : "secondary"
                                        onClicked: root.ctrl.setExecutionMode(modelData.id)
                                    }
                                }
                            }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Step pacing"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            ActionButton {
                                text: "Fast"
                                variant: root.ctrl.getPrefStr("speed_mode") !== "careful" ? "primary" : "secondary"
                                onClicked: root.ctrl.setPref("speed_mode", "fast")
                            }
                            ActionButton {
                                text: "Careful (Settle)"
                                variant: root.ctrl.getPrefStr("speed_mode") === "careful" ? "primary" : "secondary"
                                onClicked: root.ctrl.setPref("speed_mode", "careful")
                            }
                        }

                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Minimize to system tray"
                            description: "Keep NOVA running quietly in the Windows notification area."
                            checked: root.ctrl.getPrefBool("minimize_to_tray", true)
                            onToggled: function(c) { root.ctrl.setPref("minimize_to_tray", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Close button hides to tray"
                            description: "Use tray menu → Exit NOVA to shut down completely."
                            checked: root.ctrl.getPrefBool("close_to_tray", true)
                            onToggled: function(c) { root.ctrl.setPref("close_to_tray", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Start minimized in tray"
                            checked: root.ctrl.getPrefBool("start_minimized", false)
                            onToggled: function(c) { root.ctrl.setPref("start_minimized", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Launch NOVA at Windows sign-in"
                            description: "Current-user Startup shortcut only; no administrator privileges."
                            checked: root.ctrl.startupEnabled
                            onToggled: function(c) { root.ctrl.setStartupEnabled(c) }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            ActionButton {
                                text: "Run Guided Dry-Run Test"
                                variant: "secondary"
                                onClicked: root.ctrl.runQuickDryRunDemo()
                            }
                            Item { Layout.fillWidth: true }
                        }
                    }
                }

                // ── Voice ──
                Card {
                    visible: root.category === "voice"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Microphone"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            NovaComboBox {
                                Layout.fillWidth: true
                                model: root.ctrl.micList
                                currentIndex: root.ctrl.selectedMicIndex
                                onActivated: function(idx) { root.ctrl.selectMic(idx) }
                            }
                            ActionButton { text: "Refresh"; onClicked: root.ctrl.refreshMics() }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Speech language"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            NovaComboBox {
                                id: langCombo
                                Layout.fillWidth: true
                                model: ["Auto-detect (English / Hindi / Hinglish)", "English", "Hindi / Hinglish", "Spanish", "French", "German"]
                                readonly property var codes: ["auto", "en", "hi", "es", "fr", "de"]
                                currentIndex: Math.max(0, codes.indexOf(root.ctrl.getPrefStr("language_mode") || "auto"))
                                onActivated: function(idx) { root.ctrl.setPref("language_mode", codes[idx]) }
                            }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Require wake word (Hey Nova)"
                            checked: root.ctrl.getPrefBool("require_wake", true)
                            onToggled: function(c) { root.ctrl.setPref("require_wake", c) }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            visible: root.ctrl.getPrefBool("require_wake", true)
                            Text { text: "Follow-up window"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Repeater {
                                model: [{ val: 5.0, lbl: "5s" }, { val: 6.5, lbl: "6.5s" }, { val: 8.0, lbl: "8s" }]
                                delegate: ActionButton {
                                    required property var modelData
                                    text: modelData.lbl
                                    variant: Math.abs(root.ctrl.getPrefFloat("wake_follow_up_s", 6.5) - modelData.val) < 0.4 ? "primary" : "secondary"
                                    onClicked: root.ctrl.setPref("wake_follow_up_s", modelData.val)
                                }
                            }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Automatic follow-up listening"
                            checked: root.ctrl.getPrefBool("auto_follow_up", true)
                            onToggled: function(c) { root.ctrl.setPref("auto_follow_up", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Auto-run spoken commands after pause"
                            checked: root.ctrl.getPrefBool("auto_run_voice", true)
                            onToggled: function(c) { root.ctrl.setPref("auto_run_voice", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Speak responses aloud (Voice Agent Mode)"
                            checked: root.ctrl.getPrefBool("tts_enabled", false)
                            onToggled: function(c) {
                                root.ctrl.setPref("tts_enabled", c)
                                root.ctrl.setPref("interaction_mode", c ? "voice_agent" : "subtitle")
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Voice speech rate"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Repeater {
                                model: [{ val: -1, lbl: "Slow" }, { val: 1, lbl: "Normal" }, { val: 3, lbl: "Fast" }]
                                delegate: ActionButton {
                                    required property var modelData
                                    text: modelData.lbl
                                    variant: root.ctrl.getPrefInt("tts_rate", 1) === modelData.val ? "primary" : "secondary"
                                    onClicked: root.ctrl.setPref("tts_rate", modelData.val)
                                }
                            }
                            ActionButton {
                                text: "Test Voice"
                                variant: "secondary"
                                onClicked: root.ctrl.playTestVoice()
                            }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Disable microphone while hidden in tray"
                            checked: root.ctrl.getPrefBool("disable_mic_when_hidden", false)
                            onToggled: function(c) { root.ctrl.setPref("disable_mic_when_hidden", c) }
                        }
                    }
                }

                // ── Automation & Appearance ──
                Card {
                    visible: root.category === "automation"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Cursor style"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Repeater {
                                model: [{ id: "visual", lbl: "Visual" }, { id: "fast", lbl: "Fast" }, { id: "smart", lbl: "Smart" }]
                                delegate: ActionButton {
                                    required property var modelData
                                    text: modelData.lbl
                                    variant: (root.ctrl.getPrefStr("automation_mode") || "visual") === modelData.id ? "primary" : "secondary"
                                    onClicked: root.ctrl.setPref("automation_mode", modelData.id)
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Cursor speed"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Repeater {
                                model: [{ id: "slow", lbl: "Slow" }, { id: "normal", lbl: "Normal" }, { id: "fast", lbl: "Fast" }]
                                delegate: ActionButton {
                                    required property var modelData
                                    text: modelData.lbl
                                    variant: (root.ctrl.getPrefStr("cursor_speed") || "fast") === modelData.id ? "primary" : "secondary"
                                    onClicked: root.ctrl.setPref("cursor_speed", modelData.id)
                                }
                            }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Reuse existing browser tabs"
                            description: "Focus already-open tabs instead of launching duplicate windows."
                            checked: root.ctrl.getPrefBool("reuse_browser_tabs", true)
                            onToggled: function(c) { root.ctrl.setPref("reuse_browser_tabs", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Highlight targets with electric-blue overlays"
                            checked: root.ctrl.getPrefBool("highlight_targets", true)
                            onToggled: function(c) { root.ctrl.setPref("highlight_targets", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Keep 30-minute task context memory"
                            checked: root.ctrl.getPrefBool("task_context_memory", true)
                            onToggled: function(c) { root.ctrl.setPref("task_context_memory", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Reduced motion"
                            description: "Pause orb breathing and waveform motion for minimal CPU usage."
                            checked: root.ctrl.reducedMotion
                            onToggled: function(c) { root.ctrl.reducedMotion = c }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Show compact floating assistant"
                            checked: root.ctrl.floatingVisible
                            onToggled: function(c) { root.ctrl.setFloatingVisible(c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Show optional subtitles separately"
                            checked: root.ctrl.showSubtitleOverlay
                            onToggled: function(c) { root.ctrl.setPref("show_overlay", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Keep main window always on top"
                            checked: root.ctrl.getPrefBool("always_on_top", false)
                            onToggled: function(c) { root.ctrl.setPref("always_on_top", c) }
                        }
                    }
                }

                // ── Safety ──
                Card {
                    visible: root.category === "safety"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Ask confirmation before sending, deleting, paying, or quitting"
                            description: "Credentials, payments, and quit/close shortcuts (Alt+F4, Ctrl+W) always ask even if unchecked."
                            checked: root.ctrl.getPrefBool("confirm_destructive", true)
                            onToggled: function(c) { root.ctrl.setPref("confirm_destructive", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Allow Drive mode (real pointer & keyboard control)"
                            description: "When off, Drive is disabled and NOVA acts cleanly via Background, Dry-run, or Guide."
                            checked: root.ctrl.getPrefBool("drive_allowed", true)
                            onToggled: function(c) { root.ctrl.setPref("drive_allowed", c) }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Confirm countdown"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            Repeater {
                                model: [3, 5, 8, 10]
                                delegate: ActionButton {
                                    required property int modelData
                                    text: modelData + " s"
                                    variant: root.ctrl.getPrefInt("confirm_countdown_s", 8) === modelData ? "primary" : "secondary"
                                    onClicked: root.ctrl.setPref("confirm_countdown_s", modelData)
                                }
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Pointer tolerance"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            ActionButton {
                                text: "Standard (18px)"
                                variant: root.ctrl.getPrefStr("pointer_tolerance") !== "assistive" ? "primary" : "secondary"
                                onClicked: root.ctrl.setPref("pointer_tolerance", "standard")
                            }
                            ActionButton {
                                text: "Assistive (45px drift-safe)"
                                variant: root.ctrl.getPrefStr("pointer_tolerance") === "assistive" ? "primary" : "secondary"
                                onClicked: root.ctrl.setPref("pointer_tolerance", "assistive")
                            }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Emergency stop"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            StatusPill { text: "Esc twice (1s) — Always active"; dotColor: Theme.success }
                        }
                    }
                }

                // ── Privacy & Per-App Notes ──
                Card {
                    visible: root.category === "privacy"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3

                        Text {
                            Layout.fillWidth: true
                            text: "Active disclosure: " + root.ctrl.disclosureSummary
                            color: Theme.accentSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXs
                            font.weight: Font.Medium
                            wrapMode: Text.Wrap
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Screen capture scope"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            ActionButton {
                                text: "Whole screen"
                                variant: root.ctrl.captureScope !== "app" ? "primary" : "secondary"
                                onClicked: root.ctrl.setPref("capture_scope", "screen")
                            }
                            ActionButton {
                                text: "Private: one app"
                                variant: root.ctrl.captureScope === "app" ? "primary" : "secondary"
                                onClicked: {
                                    root.ctrl.refreshRunningApps()
                                    root.ctrl.setPref("capture_scope", "app")
                                }
                            }
                        }

                        RowLayout {
                            visible: root.ctrl.captureScope === "app"
                            Layout.fillWidth: true
                            Text { text: "App to share"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 145 }
                            NovaComboBox {
                                Layout.fillWidth: true
                                model: root.ctrl.runningApps.length > 0 ? root.ctrl.runningApps : [root.ctrl.privateApp || "chrome"]
                                currentIndex: Math.max(0, model.indexOf(root.ctrl.privateApp))
                                onActivated: function(idx) {
                                    if (model[idx]) root.ctrl.setPref("private_app", model[idx])
                                }
                            }
                            ActionButton { text: "Refresh"; onClicked: root.ctrl.refreshRunningApps() }
                        }

                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Hide password managers in screen frames"
                            description: "Blacks out 1Password, Bitwarden, KeePassXC, Dashlane, LastPass, Proton Pass & Credential Manager automatically."
                            checked: root.ctrl.getPrefBool("hide_password_managers", true)
                            onToggled: function(c) { root.ctrl.setPref("hide_password_managers", c) }
                        }

                        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Per-app instructions (App Notes)"
                            description: "Instructions followed ONLY while that specific app is active. Never weakens confirmation rules."
                            checked: root.ctrl.getPrefBool("app_notes_enabled", true)
                            onToggled: function(c) { root.ctrl.setPref("app_notes_enabled", c) }
                        }

                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NovaTextField {
                                Layout.preferredWidth: 150
                                placeholderText: "App (e.g. Chrome)"
                                text: root.noteAppInput
                                onTextEdited: root.noteAppInput = text
                            }
                            NovaTextField {
                                Layout.fillWidth: true
                                placeholderText: "Instruction (max 200 chars)"
                                text: root.noteTextInput
                                onTextEdited: root.noteTextInput = text
                            }
                            ActionButton {
                                text: "Add Note"
                                variant: "primary"
                                onClicked: {
                                    root.ctrl.addAppNote(root.noteAppInput, root.noteTextInput)
                                    if (!root.ctrl.appNotesError) root.noteTextInput = ""
                                }
                            }
                        }

                        Text {
                            visible: root.ctrl.appNotesError.length > 0
                            Layout.fillWidth: true
                            text: root.ctrl.appNotesError
                            color: Theme.error
                            font.pixelSize: Theme.textXs
                            wrapMode: Text.Wrap
                        }

                        Repeater {
                            model: root.ctrl.appNotesItems
                            delegate: Card {
                                required property var modelData
                                Layout.fillWidth: true
                                padX: 10; padY: 8
                                color: Theme.bgSecondary
                                RowLayout {
                                    width: parent.width
                                    spacing: 8
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 2
                                        Text {
                                            text: modelData.app || ""
                                            color: Theme.accentSecondary
                                            font.pixelSize: Theme.textXs
                                            font.weight: Font.DemiBold
                                        }
                                        Text {
                                            Layout.fillWidth: true
                                            text: (modelData.notes || []).join(" · ")
                                            color: Theme.textSecondary
                                            font.pixelSize: Theme.textXs
                                            wrapMode: Text.Wrap
                                        }
                                    }
                                    ActionButton {
                                        text: "Remove"
                                        variant: "danger"
                                        onClicked: root.ctrl.removeAppNote(modelData.app || "")
                                    }
                                }
                            }
                        }
                    }
                }

                // ── Shortcuts ──
                Card {
                    visible: root.category === "shortcuts"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Toggle voice listening"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.fillWidth: true }
                            StatusPill { text: "Ctrl + Shift + Space"; dotColor: Theme.accent }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Global emergency stop"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.fillWidth: true }
                            StatusPill { text: "Esc  Esc (within 1s)"; dotColor: Theme.warning }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Confirm / Cancel approval"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.fillWidth: true }
                            StatusPill { text: "Click Approve / Cancel"; dotColor: Theme.success }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "Security policy: Enter/Return never approves a confirmation prompt so automated typing cannot approve its own risky action."
                            color: Theme.textDim
                            font.pixelSize: Theme.textXs
                            wrapMode: Text.Wrap
                        }
                    }
                }

                // ── About & Report ──
                Card {
                    visible: root.category === "about"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        Text { text: "NOVA · Intelligence in motion."; color: Theme.textPrimary; font.pixelSize: Theme.textMd; font.weight: Font.DemiBold }
                        Text {
                            Layout.fillWidth: true
                            text: "Version 2.1.0 · MIT License · Zero-telemetry local Windows desktop assistant."
                            color: Theme.textSecondary
                            font.pixelSize: Theme.textXs
                            wrapMode: Text.Wrap
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            ActionButton {
                                text: "Copy Diagnostic Report"
                                iconSource: Theme.iconsUrl + "copy.svg"
                                onClicked: {
                                    root.ctrl.copySanitizedDiagnostics()
                                    root.copiedNotice = "Copied sanitized report to clipboard."
                                }
                            }
                            Text {
                                visible: root.copiedNotice.length > 0
                                text: root.copiedNotice
                                color: Theme.success
                                font.pixelSize: Theme.textXs
                            }
                        }
                    }
                }
            }
        }
    }
}
