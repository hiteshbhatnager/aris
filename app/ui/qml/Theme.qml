pragma Singleton
import QtQuick

QtObject {
    // ── Midnight Aurora Official Palette ──
    readonly property color bgMain: "#090B10"
    readonly property color bgSecondary: "#0E1118"
    readonly property color surface: "#12151E"
    readonly property color surfaceElevated: "#191D28"
    readonly property color surfaceHover: "#202534"
    readonly property color border: "#242936"
    readonly property color borderFocus: "#3B4C7A"

    readonly property color accent: "#5275ED"
    readonly property color accentHover: "#6485F5"
    readonly property color accentSecondary: "#A5B4FC"
    readonly property color accentSoft: "#1A2342"

    readonly property color textPrimary: "#F1F5F9"
    readonly property color textSecondary: "#87909F"
    readonly property color textDim: "#5C6575"

    readonly property color success: "#4ADE80"
    readonly property color successSoft: "#10281B"
    readonly property color warning: "#FBBF24"
    readonly property color warningSoft: "#2A210F"
    readonly property color error: "#F87171"
    readonly property color errorSoft: "#2B1519"

    // ── Typography ──
    readonly property string fontFamily: "Segoe UI Variable"
    readonly property string fontFallback: "Segoe UI"
    readonly property string monoFamily: "Cascadia Mono"

    readonly property int textXs: 11
    readonly property int textSm: 12
    readonly property int textBase: 13
    readonly property int textMd: 15
    readonly property int textLg: 18
    readonly property int textXl: 22

    // ── 4/8px Spacing System ──
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 20
    readonly property int s6: 24
    readonly property int s8: 32

    // ── Radii ──
    readonly property int rSm: 6
    readonly property int rMd: 10
    readonly property int rLg: 14
    readonly property int rPill: 999

    // ── Animation Durations (ms) ──
    readonly property int animFast: 120
    readonly property int animPage: 180
    readonly property int animFloat: 200

    // ── Resolved SVG Icons Base URL ──
    readonly property url iconsUrl: Qt.resolvedUrl("../icons/")
}
