import QtQuick

Item {
    id: key
    anchors.fill: parent
    required property var button
    readonly property string name: button.id
    readonly property bool active: deck.info.transport === name
    readonly property bool down: active || deck.info.pressed === name
    readonly property var face: down ? button.down : button.up
    Plate {
        asset: key.name + (key.down ? "_down" : "_up")
    }
    Jewel {
        region: key.face.led
        lit: key.down
        lightColor: key.name === "play" ? "#7fff92" : key.name === "stop" ? "#ff6745" : "#ffc15f"
    }
    At {
        region: key.face.symbol
        // Screen-printed transport glyphs only. The key is a Cycles plate.
        Canvas {
            anchors.fill: parent
            onPaint: {
                const ctx = getContext("2d");
                ctx.reset();
                ctx.fillStyle = "#1a1d1e";
                ctx.scale(width / 48, height / 23);
                function triangle(x, width) {
                    ctx.beginPath();
                    ctx.moveTo(x, 3);
                    ctx.lineTo(x + width, 11.5);
                    ctx.lineTo(x, 20);
                    ctx.closePath();
                    ctx.fill();
                }
                if (key.name === "play")
                    triangle(17, 16);
                else if (key.name === "stop")
                    ctx.fillRect(16, 4, 16, 16);
                else if (key.name === "pause") {
                    ctx.fillRect(16, 3, 5, 17);
                    ctx.fillRect(26, 3, 5, 17);
                } else {
                    if (key.name === "prev" || key.name === "rew") {
                        ctx.translate(48, 0);
                        ctx.scale(-1, 1);
                    }
                    if (key.name === "ff" || key.name === "rew") {
                        triangle(10, 14);
                        triangle(24, 14);
                    } else {
                        triangle(14, 15);
                        ctx.fillRect(30, 3, 4, 17);
                    }
                }
            }
        }
    }
    At {
        region: key.face.text
        Text {
            anchors.centerIn: parent
            text: key.name.toUpperCase()
            font.family: "Lato"
            font.weight: 800
            font.pixelSize: Math.round(parent.height * .78)
            font.letterSpacing: 1.75
            color: "#181a1c"
            renderType: Text.CurveRendering
        }
    }
    At {
        region: key.button.hit
        MouseArea {
            anchors.fill: parent
            enabled: !deck.simulation
            cursorShape: Qt.PointingHandCursor
            onPressed: deck.press(key.name)
            onReleased: deck.release()
            onCanceled: deck.release()
            Accessible.role: Accessible.Button
            Accessible.name: key.name
            Accessible.onPressAction: {
                deck.press(key.name);
                deck.release();
            }
        }
    }
}
