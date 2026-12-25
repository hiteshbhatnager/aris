import QtQuick
import "."

Window {
    id: annWin
    required property var ctrl
    title: "NOVA Guide"

    readonly property var items: ctrl.screenAnnotations
    visible: items.length > 0

    readonly property var primScr: Qt.application.screens[0]
    x: primScr ? (primScr.virtualX !== undefined ? primScr.virtualX : 0) : 0
    y: primScr ? (primScr.virtualY !== undefined ? primScr.virtualY : 0) : 0
    width: primScr ? (primScr.virtualGeometry ? primScr.virtualGeometry.width : primScr.width) : 1920
    height: primScr ? (primScr.virtualGeometry ? primScr.virtualGeometry.height : primScr.height) : 1080
    color: "transparent"
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    Connections {
        target: annWin.ctrl
        function onAnnotationsChanged() {
            canvas.requestPaint()
        }
    }

    Canvas {
        id: canvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            var list = annWin.ctrl.screenAnnotations
            if (!list || list.length === 0) return

            for (var i = 0; i < list.length; i++) {
                var it = list[i]
                var lx = (it.x || 0) - annWin.x
                var ly = (it.y || 0) - annWin.y
                var lw = it.w || 80
                var lh = it.h || 40
                var col = it.color || "#5275ED"
                var lbl = it.label || ""
                ctx.save()
                ctx.strokeStyle = col
                ctx.fillStyle = col
                ctx.lineWidth = 2.5

                if (it.kind === "circle") {
                    var cx = lx + lw / 2
                    var cy = ly + lh / 2
                    var rad = Math.max(12, Math.min(lw, lh) / 2)
                    ctx.beginPath()
                    ctx.arc(cx, cy, rad, 0, Math.PI * 2)
                    ctx.globalAlpha = 0.16
                    ctx.fill()
                    ctx.globalAlpha = 0.95
                    ctx.stroke()
                    if (lbl) drawLabelPill(ctx, cx, cy + rad + 16, lbl, col)
                } else if (it.kind === "arrow") {
                    var x2 = (it.x2 || (it.x + 70)) - annWin.x
                    var y2 = (it.y2 || (it.y + 40)) - annWin.y
                    var ang = Math.atan2(y2 - ly, x2 - lx)
                    var head = 13
                    ctx.lineWidth = 3
                    ctx.lineCap = "round"
                    ctx.beginPath()
                    ctx.moveTo(lx, ly)
                    ctx.lineTo(x2 - Math.cos(ang) * head * 0.55, y2 - Math.sin(ang) * head * 0.55)
                    ctx.stroke()
                    ctx.beginPath()
                    ctx.moveTo(x2, y2)
                    ctx.lineTo(x2 - Math.cos(ang - Math.PI / 7) * head, y2 - Math.sin(ang - Math.PI / 7) * head)
                    ctx.lineTo(x2 - Math.cos(ang + Math.PI / 7) * head, y2 - Math.sin(ang + Math.PI / 7) * head)
                    ctx.closePath()
                    ctx.fill()
                    if (lbl) drawLabelPill(ctx, lx, ly - 16, lbl, col)
                } else if (it.kind === "step") {
                    ctx.beginPath()
                    ctx.arc(lx, ly, 13, 0, Math.PI * 2)
                    ctx.fill()
                    ctx.fillStyle = "#FFFFFF"
                    ctx.font = "bold 12px 'Segoe UI'"
                    ctx.textAlign = "center"
                    ctx.textBaseline = "middle"
                    ctx.fillText(String(it.step_num || 1), lx, ly + 0.5)
                    if (lbl) drawLabelPill(ctx, lx + 20, ly, lbl, col, true)
                } else if (it.kind === "card" || it.kind === "label") {
                    drawLabelPill(ctx, lx, ly, lbl || "NOVA Guide", col, false)
                } else {
                    // rounded highlight box
                    roundRect(ctx, lx, ly, lw, lh, 8)
                    ctx.globalAlpha = 0.14
                    ctx.fill()
                    ctx.globalAlpha = 0.95
                    ctx.stroke()
                    if (lbl) drawLabelPill(ctx, lx + lw / 2, ly - 14, lbl, col)
                }
                ctx.restore()
            }
        }

        function roundRect(ctx, x, y, w, h, r) {
            ctx.beginPath()
            ctx.moveTo(x + r, y)
            ctx.lineTo(x + w - r, y)
            ctx.quadraticCurveTo(x + w, y, x + w, y + r)
            ctx.lineTo(x + w, y + h - r)
            ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h)
            ctx.lineTo(x + r, y + h)
            ctx.quadraticCurveTo(x, y + h, x, y + h - r)
            ctx.lineTo(x, y + r)
            ctx.quadraticCurveTo(x, y, x + r, y)
            ctx.closePath()
        }

        function drawLabelPill(ctx, cx, cy, txt, borderCol, alignLeft) {
            ctx.font = "600 12px 'Segoe UI'"
            var m = ctx.measureText(txt)
            var pw = Math.min(360, m.width + 20)
            var ph = 24
            var px = alignLeft ? cx : Math.max(8, Math.min(canvas.width - pw - 8, cx - pw / 2))
            var py = Math.max(8, Math.min(canvas.height - ph - 8, cy - ph / 2))
            ctx.globalAlpha = 0.94
            ctx.fillStyle = "#0E1118"
            roundRect(ctx, px, py, pw, ph, 12)
            ctx.fill()
            ctx.strokeStyle = borderCol
            ctx.lineWidth = 1.4
            ctx.stroke()
            ctx.fillStyle = "#F1F5F9"
            ctx.textAlign = "left"
            ctx.textBaseline = "middle"
            ctx.fillText(txt.slice(0, 56), px + 10, py + ph / 2 + 0.5)
        }
    }
}
