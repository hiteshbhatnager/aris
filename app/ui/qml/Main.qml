import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "."
import "components"
import "pages"

ApplicationWindow {
    id: mainWin
    required property var ctrl
    width: 1080
    height: 640
    minimumWidth: 820
    minimumHeight: 540
    visible: !mainWin.ctrl.startMinimized
    title: "NOVA"
    color: Theme.bgMain
    flags: Qt.Window | Qt.FramelessWindowHint | Qt.WindowMinimizeButtonHint | Qt.WindowMaximizeButtonHint

    property string currentPage: "home"
    property bool sidebarCollapsed: false

    readonly property var pageTitleMap: ({
        "home": "Home",
        "activity": "Activity",
        "memory": "Memory",
        "models": "AI Models",
        "settings": "Settings",
        "diagnostics": "Diagnostics"
    })

    // Subtle outer border for frameless window
    Rectangle {
        anchors.fill: parent
        color: Theme.bgMain
        border.color: Theme.border
        border.width: 1

        RowLayout {
            anchors.fill: parent
            anchors.margins: 1
            spacing: 0

            // â”€â”€ Collapsible Navigation Sidebar â”€â”€
            Rectangle {
                id: sidebar
                Layout.fillHeight: true
                Layout.preferredWidth: mainWin.sidebarCollapsed ? 60 : 210
                color: Theme.bgSecondary
                Behavior on Layout.preferredWidth { NumberAnimation { duration: Theme.animPage; easing.type: Easing.OutCubic } }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 10
                    spacing: 4

                    // Brand + collapse toggle
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 40
                        spacing: 8

                        Image {
                            visible: !mainWin.sidebarCollapsed
                            source: Theme.iconsUrl + "nova_mark.svg"
                            width: 24; height: 24
                            sourceSize.width: 48; sourceSize.height: 48
                            smooth: true
                        }
                        Text {
                            visible: !mainWin.sidebarCollapsed
                            text: "NOVA"
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textMd
                            font.weight: Font.Bold
                        }
                        Item { Layout.fillWidth: true; visible: !mainWin.sidebarCollapsed }
                        IconBtn {
                            iconSource: Theme.iconsUrl + "sidebar.svg"
                            btnSize: 28
                            iconSize: 14
                            baseColor: "transparent"
                            strokeColor: "transparent"
                            onClicked: mainWin.sidebarCollapsed = !mainWin.sidebarCollapsed
                        }
                    }

                    Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border; Layout.bottomMargin: 6 }

                    NavItem {
                        Layout.fillWidth: true
                        label: "New Session"
                        iconSource: Theme.iconsUrl + "plus.svg"
                        collapsed: mainWin.sidebarCollapsed
                        onClicked: {
                            mainWin.ctrl.newSession()
                            mainWin.currentPage = "home"
                        }
                    }
                    NavItem { Layout.fillWidth: true; label: "Home"; iconSource: Theme.iconsUrl + "home.svg"; active: mainWin.currentPage === "home"; collapsed: mainWin.sidebarCollapsed; onClicked: mainWin.currentPage = "home" }
                    NavItem { Layout.fillWidth: true; label: "Activity"; iconSource: Theme.iconsUrl + "activity.svg"; active: mainWin.currentPage === "activity"; collapsed: mainWin.sidebarCollapsed; onClicked: mainWin.currentPage = "activity" }
                    NavItem { Layout.fillWidth: true; label: "Memory"; iconSource: Theme.iconsUrl + "database.svg"; active: mainWin.currentPage === "memory"; collapsed: mainWin.sidebarCollapsed; onClicked: { mainWin.ctrl.refreshMemory(); mainWin.currentPage = "memory" } }
                    NavItem { Layout.fillWidth: true; label: "AI Models"; iconSource: Theme.iconsUrl + "cpu.svg"; active: mainWin.currentPage === "models"; collapsed: mainWin.sidebarCollapsed; onClicked: mainWin.currentPage = "models" }
                    NavItem { Layout.fillWidth: true; label: "Settings"; iconSource: Theme.iconsUrl + "settings.svg"; active: mainWin.currentPage === "settings"; collapsed: mainWin.sidebarCollapsed; onClicked: mainWin.currentPage = "settings" }
                    NavItem { Layout.fillWidth: true; label: "Diagnostics"; iconSource: Theme.iconsUrl + "stethoscope.svg"; active: mainWin.currentPage === "diagnostics"; collapsed: mainWin.sidebarCollapsed; onClicked: { mainWin.ctrl.refreshDiagnostics(); mainWin.currentPage = "diagnostics" } }

                    Item { Layout.fillHeight: true }

                    Rectangle { visible: !mainWin.sidebarCollapsed; Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }
                    ColumnLayout {
                        visible: !mainWin.sidebarCollapsed
                        Layout.fillWidth: true
                        Layout.topMargin: 6
                        spacing: 2
                        Text {
                            text: mainWin.ctrl.appsIndexedText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textXs
                        }
                        Text {
                            text: "Ctrl + Shift + Space"
                            color: Theme.textDim
                            font.family: Theme.monoFamily
                            font.pixelSize: 10
                        }
                    }
                }
            }

            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.border }

            // â”€â”€ Main Content Area â”€â”€
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // Custom frameless draggable titlebar
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 50
                    color: Theme.bgMain

                    DragHandler {
                        onActiveChanged: if (active) mainWin.startSystemMove()
                    }

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s6
                        anchors.rightMargin: Theme.s3
                        spacing: Theme.s2

                        Text {
                            text: mainWin.pageTitleMap[mainWin.currentPage] || "Home"
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.textMd
                            font.weight: Font.DemiBold
                        }

                        Item { Layout.fillWidth: true }

                        ActionButton {
                            text: mainWin.ctrl.interactionMode === "voice_agent" ? "Voice Agent" : "Subtitle Mode"
                            variant: mainWin.ctrl.interactionMode === "voice_agent" ? "primary" : "secondary"
                            onClicked: mainWin.ctrl.toggleInteractionMode()
                        }

                        StatusPill {
                            text: mainWin.ctrl.statusTitle
                            dotColor: mainWin.ctrl.statusColor
                        }

                        IconBtn {
                            iconSource: Theme.iconsUrl + "expand.svg"
                            btnSize: 28
                            iconSize: 13
                            baseColor: Theme.surface
                            strokeColor: Theme.border
                            onClicked: mainWin.ctrl.setFloatingVisible(!mainWin.ctrl.floatingVisible)
                        }

                        // Native window controls
                        IconBtn {
                            iconSource: Theme.iconsUrl + "minus.svg"
                            btnSize: 28; iconSize: 12
                            baseColor: "transparent"; strokeColor: "transparent"
                            onClicked: mainWin.showMinimized()
                        }
                        IconBtn {
                            iconSource: Theme.iconsUrl + "maximize.svg"
                            btnSize: 28; iconSize: 11
                            baseColor: "transparent"; strokeColor: "transparent"
                            onClicked: if (mainWin.visibility === Window.Maximized) mainWin.showNormal(); else mainWin.showMaximized()
                        }
                        IconBtn {
                            iconSource: Theme.iconsUrl + "x.svg"
                            btnSize: 28; iconSize: 13
                            baseColor: "transparent"; strokeColor: "transparent"
                            hoverColor: Theme.errorSoft
                            onClicked: mainWin.ctrl.requestClose()
                        }
                    }
                }

                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: Theme.border }

                // Page stack with smooth subtle opacity fade
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    HomePage { id: homePage; anchors.fill: parent; visible: mainWin.currentPage === "home"; ctrl: mainWin.ctrl; activeWindow: mainWin.visible }
                    ActivityPage { id: activityPage; anchors.fill: parent; visible: mainWin.currentPage === "activity"; ctrl: mainWin.ctrl }
                    MemoryPage { id: memoryPage; anchors.fill: parent; visible: mainWin.currentPage === "memory"; ctrl: mainWin.ctrl }
                    AIModelsPage { id: modelsPage; anchors.fill: parent; visible: mainWin.currentPage === "models"; ctrl: mainWin.ctrl }
                    SettingsPage { id: settingsPage; anchors.fill: parent; visible: mainWin.currentPage === "settings"; ctrl: mainWin.ctrl }
                    DiagnosticsPage { id: diagPage; anchors.fill: parent; visible: mainWin.currentPage === "diagnostics"; ctrl: mainWin.ctrl }
                }
            }
        }
    }

    FloatingWindow {
        ctrl: mainWin.ctrl
    }

    SubtitleWindow {
        ctrl: mainWin.ctrl
    }

    NovaCursorWindow {
        ctrl: mainWin.ctrl
    }

    onClosing: function(close) {
        if (!mainWin.ctrl.forceExit && mainWin.ctrl.getPrefBool("close_to_tray", true)) {
            close.accepted = false
            mainWin.hide()
        } else if (!mainWin.ctrl.forceExit) {
            close.accepted = false
            mainWin.ctrl.exitApp()
        }
    }
}
