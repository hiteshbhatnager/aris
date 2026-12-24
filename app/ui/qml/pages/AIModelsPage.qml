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
                    text: "AI Models"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textMd
                    font.weight: Font.DemiBold
                }
                Text {
                    text: "Paste an API key. NOVA detects the provider locally, validates compatible tool-calling models, and routes tasks automatically (free tier first)."
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.textXs
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                }
            }

            // Simplified API-key-only connection card (no mandatory provider/model/endpoint pickers)
            Card {
                Layout.fillWidth: true
                padX: 18
                padY: 16

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        NovaTextField {
                            id: keyField
                            Layout.fillWidth: true
                            placeholderText: root.ctrl.byokHasSavedKey
                                ? "Stored securely in Windows Credential Manager (paste new key to replace or add)"
                                : "Paste API key (AIza…, AQ.…, sk-ant-…, sk-or-…, gsk_…, sk-…, xai-…)"
                            echoMode: root.showKey ? TextInput.Normal : TextInput.Password
                            text: root.ctrl.byokApiKeyInput
                            enabled: !root.ctrl.byokBusy
                            onTextEdited: root.ctrl.byokApiKeyInput = text
                            Keys.onReturnPressed: if (!root.ctrl.byokBusy) root.ctrl.connectAutomatically()
                        }
                        ActionButton {
                            text: root.showKey ? "Hide" : "Show"
                            iconSource: Theme.iconsUrl + "eye.svg"
                            onClicked: root.showKey = !root.showKey
                        }
                    }

                    // Minimal inline provider confirmation (shown ONLY for ambiguous key formats before any HTTP request)
                    Rectangle {
                        visible: root.ctrl.byokNeedsProviderConfirm
                        Layout.fillWidth: true
                        implicitHeight: confirmCol.implicitHeight + 16
                        radius: Theme.rSm
                        color: Theme.surfaceElevated
                        border.color: Theme.accent
                        border.width: 1

                        ColumnLayout {
                            id: confirmCol
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: Theme.s2
                            Text {
                                Layout.fillWidth: true
                                text: "Confirm provider for this ambiguous key before NOVA sends any request:"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                font.weight: Font.Medium
                                wrapMode: Text.Wrap
                            }
                            Flow {
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                Repeater {
                                    model: root.ctrl.byokConfirmCandidateNames
                                    ActionButton {
                                        text: modelData
                                        variant: index === root.ctrl.byokConfirmSelectedIndex ? "primary" : "secondary"
                                        enabled: !root.ctrl.byokBusy
                                        onClicked: root.ctrl.selectConfirmProvider(index)
                                    }
                                }
                            }
                        }
                    }

                    // Explicit authorization prompt when free-tier status cannot be established
                    Rectangle {
                        visible: root.ctrl.byokNeedsPaidConsent
                        Layout.fillWidth: true
                        implicitHeight: paidCol.implicitHeight + 16
                        radius: Theme.rSm
                        color: Theme.surfaceElevated
                        border.color: Theme.warning
                        border.width: 1

                        RowLayout {
                            id: paidCol
                            anchors.fill: parent
                            anchors.margins: 8
                            spacing: Theme.s3
                            Text {
                                Layout.fillWidth: true
                                text: "Free-tier status could not be confirmed for these models. Connecting may incur provider charges."
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                wrapMode: Text.Wrap
                            }
                            ActionButton {
                                text: "Allow Paid Models & Connect"
                                variant: "primary"
                                enabled: !root.ctrl.byokBusy
                                onClicked: root.ctrl.authorizePaidAndConnect()
                            }
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        ActionButton {
                            text: root.ctrl.byokBusy ? "Connecting…" : "Connect Automatically"
                            variant: "primary"
                            iconSource: Theme.iconsUrl + "key.svg"
                            enabled: !root.ctrl.byokBusy
                            onClicked: root.ctrl.connectAutomatically()
                        }
                        ActionButton {
                            text: "Add Another API Key"
                            variant: "secondary"
                            iconSource: Theme.iconsUrl + "plus.svg"
                            enabled: !root.ctrl.byokBusy
                            onClicked: {
                                root.ctrl.startAddAnotherKey()
                                keyField.forceActiveFocus()
                            }
                        }
                        ActionButton {
                            text: "Remove Connected Key"
                            variant: "danger"
                            iconSource: Theme.iconsUrl + "trash.svg"
                            enabled: !root.ctrl.byokBusy && (root.ctrl.byokHasConnectedKeys || root.ctrl.byokHasSavedKey)
                            onClicked: root.ctrl.removeConnectedKey()
                        }
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8
                        Rectangle {
                            width: 8
                            height: 8
                            radius: 4
                            color: root.ctrl.byokStatusColor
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
            }

            // Read-only Automatically Detected Provider, Selected Task Models & Quota/Usage Details
            Card {
                Layout.fillWidth: true
                padX: 18
                padY: 16

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3

                    Text {
                        Layout.fillWidth: true
                        text: root.ctrl.byokDetectedProviderText
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textSm
                        font.weight: Font.DemiBold
                        wrapMode: Text.Wrap
                    }

                    // Read-only connected keys list (click to focus usage or remove specific key)
                    Flow {
                        visible: root.ctrl.byokConnectedKeys.length > 0
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        Repeater {
                            model: root.ctrl.byokConnectedKeys
                            ActionButton {
                                text: modelData.provider + " · " + modelData.model
                                variant: modelData.selected ? "primary" : "secondary"
                                iconSource: Theme.iconsUrl + "cpu.svg"
                                onClicked: root.ctrl.selectConnectedKey(modelData.profile_id)
                            }
                        }
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                    Text {
                        text: "Automatic Task Selection (Read-Only)"
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        font.weight: Font.DemiBold
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.ctrl.byokActiveModelsText
                        color: Theme.textPrimary
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.textXs
                        wrapMode: Text.Wrap
                    }

                    Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

                    Text {
                        text: "Quota & Usage (Read-Only)"
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                        font.weight: Font.DemiBold
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root.ctrl.byokUsageText
                        color: Theme.textDim
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.textXs
                        wrapMode: Text.Wrap
                    }
                }
            }

            Item { implicitHeight: 24 }
        }
    }
}
