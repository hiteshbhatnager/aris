import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl
    property bool showKey: false

    ScrollView {
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth

        ColumnLayout {
            width: parent.width - Theme.s6 * 2
            x: Theme.s6
            y: Theme.s5
            spacing: Theme.s4

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: "AI Models & Providers (BYOK)"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textMd
                    font.weight: Font.DemiBold
                }
                Text {
                    text: "Connect your own API key securely via Windows Credential Manager. Models are discovered dynamically from each provider's official API."
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textXs
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }

            // Provider & credentials card
            Card {
                Layout.fillWidth: true
                padX: 18
                padY: 16

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: Theme.s3
                        columnSpacing: Theme.s3

                        Text { text: "Saved Profile"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm; Layout.preferredWidth: 130 }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NovaComboBox {
                                Layout.fillWidth: true
                                model: root.ctrl.byokProfileLabels
                                currentIndex: root.ctrl.byokProfileIndex
                                onActivated: function(idx) { root.ctrl.selectByokProfile(idx) }
                            }
                            ActionButton { text: "New"; onClicked: root.ctrl.newByokProfile() }
                        }

                        Text { text: "AI Provider"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        NovaComboBox {
                            Layout.fillWidth: true
                            model: root.ctrl.byokProviderNames
                            currentIndex: root.ctrl.byokProviderIndex
                            onActivated: function(idx) { root.ctrl.selectByokProvider(idx) }
                        }

                        Text { text: "Profile Name"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        NovaTextField {
                            Layout.fillWidth: true
                            placeholderText: "e.g. Personal Gemini"
                            text: root.ctrl.byokProfileName
                            onTextEdited: root.ctrl.byokProfileName = text
                        }

                        Text { text: "API Base URL"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        NovaTextField {
                            Layout.fillWidth: true
                            placeholderText: "https://api.example.com/v1"
                            text: root.ctrl.byokBaseUrl
                            onTextEdited: root.ctrl.byokBaseUrl = text
                        }

                        Text { text: "API Key"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NovaTextField {
                                id: keyField
                                Layout.fillWidth: true
                                placeholderText: "Stored securely — never saved to JSON"
                                echoMode: root.showKey ? TextInput.Normal : TextInput.Password
                                text: root.ctrl.byokApiKeyInput
                                onTextEdited: root.ctrl.byokApiKeyInput = text
                            }
                            ActionButton {
                                text: root.showKey ? "Hide" : "Show"
                                onClicked: root.showKey = !root.showKey
                            }
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        ActionButton { text: "Verify Key & Fetch Models"; variant: "primary"; iconSource: Theme.iconsUrl + "key.svg"; onClicked: root.ctrl.verifyAndFetchModels() }
                        ActionButton { text: "Refresh Models"; iconSource: Theme.iconsUrl + "refresh.svg"; onClicked: root.ctrl.verifyAndFetchModels() }
                        ActionButton { text: "Cancel"; onClicked: root.ctrl.cancelByokRequest() }
                        ActionButton { text: "Remove Key"; variant: "danger"; onClicked: root.ctrl.removeByokKey() }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.ctrl.byokStatusText
                        color: root.ctrl.byokStatusColor
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        font.weight: Font.Medium
                        wrapMode: Text.Wrap
                    }
                }
            }

            // Dynamic model discovery & role assignment card
            Card {
                Layout.fillWidth: true
                padX: 18
                padY: 16

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3

                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        rowSpacing: Theme.s3
                        columnSpacing: Theme.s3

                        Text { text: "Search Models"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm; Layout.preferredWidth: 130 }
                        NovaTextField {
                            Layout.fillWidth: true
                            placeholderText: "Filter discovered models…"
                            text: root.ctrl.byokModelFilter
                            onTextEdited: root.ctrl.setByokModelFilter(text)
                        }

                        Text { text: "Model"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NovaComboBox {
                                Layout.fillWidth: true
                                enabled: root.ctrl.byokDiscoveredModels.length > 0 || root.ctrl.byokManualModel
                                editable: root.ctrl.byokManualModel
                                model: root.ctrl.byokDiscoveredModels
                                onActivated: function(idx) { root.ctrl.selectByokModel(idx) }
                                onEditTextChanged: if (root.ctrl.byokManualModel) root.ctrl.byokSelectedModel = editText
                            }
                            ActionButton { text: "Test Model"; onClicked: root.ctrl.testByokModel() }
                        }

                        Text { text: "Assign Role"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.textSm }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NovaComboBox {
                                Layout.fillWidth: true
                                model: ["Main Intelligence", "Computer Automation", "Speech Recognition", "Vision"]
                                currentIndex: root.ctrl.byokRoleIndex
                                onActivated: function(idx) { root.ctrl.byokRoleIndex = idx }
                            }
                            ActionButton { text: "Save & Activate"; variant: "primary"; onClicked: root.ctrl.saveAndActivateByok() }
                        }
                    }

                    ToggleSwitch {
                        Layout.fillWidth: true
                        checked: root.ctrl.byokManualModel
                        label: "Allow manual model ID entry"
                        description: "Use only for providers without a public model-listing API (e.g. Perplexity)."
                        onToggled: function(c) { root.ctrl.byokManualModel = c }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.ctrl.byokCapabilitiesText
                        color: Theme.textDim
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.textXs
                        wrapMode: Text.Wrap
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                    ToggleSwitch {
                        Layout.fillWidth: true
                        checked: root.ctrl.byokFallbackEnabled
                        label: "Enable optional fallback provider"
                        description: "Off by default. Fallback shares task context and may incur provider charges."
                        onToggled: function(c) { root.ctrl.setByokFallbackEnabled(c) }
                    }
                }
            }

            Item { implicitHeight: 24 }
        }
    }
}
