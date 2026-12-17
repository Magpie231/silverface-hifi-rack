pragma ComponentBehavior: Bound
import QtQuick

Item {
    anchors.fill: parent
    At {
        id: strip
        region: "vfd"
        clip: true
        readonly property bool scroll: first.implicitWidth > width
        readonly property real gap: height * 1.62
        Item {
            anchors.fill: parent
            layer.enabled: true
            layer.smooth: true
            layer.effect: ShaderEffect {
                property variant source
                property vector2d texel: Qt.vector2d(1 / strip.width, 1 / strip.height)
                property color glow: "#48e2c4"
                property real etch: 1
                fragmentShader: "qrc:/shaders/phosphor.frag.qsb"
            }
            Text {
                id: first
                x: strip.scroll ? -(deck.marquee % (implicitWidth + strip.gap)) : 0
                anchors.verticalCenter: parent.verticalCenter
                text: deck.info.track
                font.family: "DejaVu Sans Mono"
                font.pixelSize: Math.round(strip.height * .535)
                font.weight: 600
                font.letterSpacing: .49
                color: deck.info.connected ? "#a7ffdf" : "#78b9a7"
                renderType: Text.CurveRendering
                textFormat: Text.PlainText
            }
            Text {
                visible: strip.scroll
                x: first.x + first.implicitWidth + strip.gap
                anchors.verticalCenter: parent.verticalCenter
                text: first.text
                font: first.font
                color: first.color
                renderType: Text.CurveRendering
                textFormat: Text.PlainText
            }
        }
    }
    At {
        id: timer
        region: "clock"
        function stamp(seconds) {
            const n = Math.max(0, Math.floor(seconds));
            const m = Math.floor(n / 60);
            return (m < 10 ? "0" : "") + m + ":" + (n % 60 < 10 ? "0" : "") + (n % 60);
        }
        Canvas {
            id: digits
            anchors.fill: parent
            readonly property string value: timer.stamp(deck.time) + "/" + timer.stamp(deck.info.duration)
            onValueChanged: requestPaint()
            layer.enabled: true
            layer.smooth: true
            layer.effect: ShaderEffect {
                property variant source
                property vector2d texel: Qt.vector2d(1 / timer.width, 1 / timer.height)
                property color glow: "#ff7729"
                property real etch: 0
                fragmentShader: "qrc:/shaders/phosphor.frag.qsb"
            }
            onPaint: {
                const ctx = getContext("2d");
                ctx.reset();
                const code = [0x3f, 6, 0x5b, 0x4f, 0x66, 0x6d, 0x7d, 7, 0x7f, 0x6f];
                const segments = [[3, 2, 15, 2], [17, 4, 17, 16], [17, 19, 17, 31], [15, 33, 3, 33], [1, 31, 1, 19], [1, 16, 1, 4], [3, 17.5, 15, 17.5]];
                const unit = 24 * (value.length - 3) + 2 * 10 + 25;
                const k = Math.min((width - 11) / unit, (height - 10) / 36);
                ctx.translate((width - unit * k) / 2 + 2 * k, (height - 35 * k) / 2);
                ctx.scale(k, k);
                function segment(p, lit) {
                    const dx = p[2] - p[0], dy = p[3] - p[1];
                    const length = Math.sqrt(dx * dx + dy * dy);
                    ctx.save();
                    ctx.translate(p[0], p[1]);
                    ctx.rotate(Math.atan2(dy, dx));
                    ctx.fillStyle = lit ? "#ffba60" : "#413025";
                    ctx.beginPath();
                    ctx.moveTo(-.61, 0);
                    ctx.lineTo(.97, -1.44);
                    ctx.lineTo(length - .97, -1.44);
                    ctx.lineTo(length + .61, 0);
                    ctx.lineTo(length - .97, 1.44);
                    ctx.lineTo(.97, 1.44);
                    ctx.closePath();
                    ctx.fill();
                    ctx.restore();
                }
                for (let c of value) {
                    if (c === "/") {
                        segment([2, 32, 16, 3], true);
                        ctx.translate(25, 0);
                    } else if (c === ":") {
                        segment([1, 9, 1, 12.4], true);
                        segment([1, 22.6, 1, 26], true);
                        ctx.translate(10, 0);
                    } else {
                        for (let n = 0; n < 7; n++)
                            segment(segments[n], code[Number(c)] & (1 << n));
                        ctx.translate(24, 0);
                    }
                }
            }
        }
    }
}
