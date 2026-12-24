import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property string category: "general"

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s6
        spacing: Theme.s4

        // Category pills
        Flow {
            Layout.fillWidth: true
            spacing: Theme.s2

            Repeater {
                model: [
                    { id: "general", label: "General" },
                    { id: "voice", label: "Voice" },
                    { id: "automation", label: "Automation" },
                    { id: "appearance", label: "Appearance" },
                    { id: "privacy", label: "Privacy" }
                ]
                delegate: ActionButton {
                    required property var modelData
                    text: modelData.label
                    variant: root.category === modelData.id ? "primary" : "secondary"
                    onClicked: root.category = modelData.id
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

                // General
                Card {
                    visible: root.category === "general"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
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
                    }
                }

                // Voice
                Card {
                    visible: root.category === "voice"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "Microphone"; color: Theme.textSecondary; font.pixelSize: Theme.textSm; Layout.preferredWidth: 130 }
                            NovaComboBox {
                                Layout.fillWidth: true
                                model: root.ctrl.micList
                                currentIndex: root.ctrl.selectedMicIndex
                                onActivated: function(idx) { root.ctrl.selectMic(idx) }
                            }
                            ActionButton { text: "Refresh"; onClicked: root.ctrl.refreshMics() }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Require wake word (Hey Nova)"
                            checked: root.ctrl.getPrefBool("require_wake", true)
                            onToggled: function(c) { root.ctrl.setPref("require_wake", c) }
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
                            onToggled: function(c) { root.ctrl.setPref("tts_enabled", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Disable microphone while hidden in tray"
                            checked: root.ctrl.getPrefBool("disable_mic_when_hidden", false)
                            onToggled: function(c) { root.ctrl.setPref("disable_mic_when_hidden", c) }
                        }
                    }
                }

                // Automation
                Card {
                    visible: root.category === "automation"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Reuse existing browser tabs"
                            description: "Focus already-open tabs instead of launching duplicate windows."
                            checked: root.ctrl.getPrefBool("reuse_browser_tabs", true)
                            onToggled: function(c) { root.ctrl.setPref("reuse_browser_tabs", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Highlight targets with electric-blue ring"
                            checked: root.ctrl.getPrefBool("highlight_targets", true)
                            onToggled: function(c) { root.ctrl.setPref("highlight_targets", c) }
                        }
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Keep 30-minute task context memory"
                            checked: root.ctrl.getPrefBool("task_context_memory", true)
                            onToggled: function(c) { root.ctrl.setPref("task_context_memory", c) }
                        }
                    }
                }

                // Appearance
                Card {
                    visible: root.category === "appearance"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Reduced motion"
                            description: "Pause orb breathing and waveform motion for minimal CPU/GPU usage."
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

                // Privacy
                Card {
                    visible: root.category === "privacy"
                    Layout.fillWidth: true
                    padX: 18; padY: 16
                    ColumnLayout {
                        width: parent.width
                        spacing: Theme.s3
                        ToggleSwitch {
                            Layout.fillWidth: true
                            label: "Ask confirmation before destructive or send actions"
                            description: "Guards delete, shutdown, external send, and close-app commands."
                            checked: root.ctrl.getPrefBool("confirm_destructive", true)
                            onToggled: function(c) { root.ctrl.setPref("confirm_destructive", c) }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "API keys are stored exclusively in Windows Credential Manager (never in nova_prefs.json, SQLite, or logs) and excluded from screen capture prompts."
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXs
                            wrapMode: Text.Wrap
                        }
                    }
                }
            }
        }
    }
}
