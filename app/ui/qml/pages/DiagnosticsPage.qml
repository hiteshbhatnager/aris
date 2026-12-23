import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root
    required property var ctrl

    ScrollView {
        anchors.fill: parent
        clip: true
        contentWidth: availableWidth

        ColumnLayout {
            width: parent.width - Theme.s6 * 2
            x: Theme.s6
            y: Theme.s5
            spacing: Theme.s4

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text {
                        text: "System Diagnostics"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textMd
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: "Live telemetry — API keys and sensitive user content are strictly redacted."
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textXs
                    }
                }
                ActionButton {
                    text: "Refresh"
                    iconSource: Theme.iconsUrl + "refresh.svg"
                    onClicked: root.ctrl.refreshDiagnostics()
                }
                ActionButton {
                    text: "Copy Diagnostics"
                    iconSource: Theme.iconsUrl + "copy.svg"
                    onClicked: root.ctrl.copySanitizedDiagnostics()
                }
            }

            // Responsive telemetry grid (2 columns on compact windows, 3 on wider — prevents clipping!)
            GridLayout {
                Layout.fillWidth: true
                columns: root.width < 700 ? 2 : 3
                rowSpacing: Theme.s2
                columnSpacing: Theme.s2

                Repeater {
                    model: root.ctrl.diagTiles
                    delegate: Card {
                        required property var modelData
                        Layout.fillWidth: true
                        padX: 14
                        padY: 11

                        ColumnLayout {
                            width: parent.width
                            spacing: 4
                            Text {
                                text: modelData.label || ""
                                color: Theme.textDim
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.textXs
                                font.weight: Font.DemiBold
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.value || "—"
                                color: Theme.textPrimary
                                font.family: Theme.monoFamily
                                font.pixelSize: Theme.textSm
                                wrapMode: Text.WrapAnywhere
                            }
                        }
                    }
                }
            }

            // Safe recovery controls
            Card {
                Layout.fillWidth: true
                padX: 16
                padY: 14

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Text {
                        text: "Recovery Controls"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.textSm
                        font.weight: Font.DemiBold
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        ActionButton { text: "Reset Voice Engine"; variant: "primary"; onClicked: root.ctrl.resetVoiceEngine() }
                        ActionButton { text: "Reconnect Browser"; onClicked: root.ctrl.reconnectBrowser() }
                        ActionButton { text: "Restart UIA Worker"; onClicked: root.ctrl.restartUiaWorker() }
                        ActionButton { text: "Cancel Current Task"; variant: "danger"; onClicked: root.ctrl.stopAll() }
                    }
                }
            }

            Item { implicitHeight: 20 }
        }
    }
}
