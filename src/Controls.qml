pragma ComponentBehavior: Bound
import QtQuick

Item {
    id: controls
    anchors.fill: parent
    property bool pressed: false
    Plate {
        asset: "source_" + deck.info.source + (controls.pressed ? "_down" : "")
    }
    Repeater {
        model: geo.source
        delegate: At {
            id: detent
            required property var modelData
            required property int index
            region: modelData.hit
            MouseArea {
                anchors.fill: parent
                enabled: !deck.simulation
                cursorShape: Qt.PointingHandCursor
                onPressed: controls.pressed = true
                onCanceled: controls.pressed = false
                onReleased: mouse => {
                    controls.pressed = false;
                    const point = mapToItem(controls, mouse.x, mouse.y);
                    let candidate = detent.index;
                    let nearest = Infinity;
                    for (let i = 0; i < geo.source.length; ++i) {
                        const gap = Math.abs(geo.source[i].pivot.x - point.x);
                        if (gap < nearest) {
                            nearest = gap;
                            candidate = i;
                        }
                    }
                    if (candidate === detent.index && deck.info.source === detent.modelData.id)
                        candidate = (candidate + 1) % geo.source.length;
                    deck.select(geo.source[candidate].id);
                }
                Accessible.name: "Source " + detent.modelData.id
                Accessible.role: Accessible.RadioButton
                Accessible.checked: deck.info.source === detent.modelData.id
                Accessible.onPressAction: deck.select(detent.modelData.id)
            }
        }
    }
    Repeater {
        model: ["aud", "mpv"]
        delegate: Item {
            id: lamp
            anchors.fill: parent
            required property string modelData
            readonly property bool tape: modelData === "aud"
            readonly property bool active: deck.info.player === (tape ? "audacious" : "mpv")
            readonly property color incandescent: tape ? "#ffd487" : "#9aeacb"
            At {
                region: "lamp_" + lamp.modelData
                Texture {
                    id: lens
                    asset: "lamp_" + lamp.modelData
                }
                ShaderEffect {
                    anchors.fill: parent
                    opacity: lamp.active ? .96 : .11
                    Behavior on opacity {
                        enabled: !deck.frozen
                        NumberAnimation {
                            duration: 142
                            easing.type: Easing.InOutSine
                        }
                    }
                    property variant source: lens
                    property color tint: lamp.active ? lamp.incandescent : "#889691"
                    property real textureAmount: 1
                    fragmentShader: "qrc:/shaders/tint.frag.qsb"
                }
            }
            At {
                region: "lamp_" + lamp.modelData + "_label"
                Text {
                    anchors.fill: parent
                    text: lamp.tape ? "TAPE  /  AUDACIOUS" : "AUX  /  MPV"
                    verticalAlignment: Text.AlignVCenter
                    horizontalAlignment: Text.AlignHCenter
                    font.family: "Lato"
                    font.pixelSize: Math.round(height * .45)
                    font.weight: 800
                    font.letterSpacing: 1.38
                    fontSizeMode: Text.HorizontalFit
                    color: lamp.active ? "#291d0e" : "#8a8b7f"
                    renderType: Text.CurveRendering
                }
                MouseArea {
                    anchors.fill: parent
                    enabled: !deck.simulation
                    cursorShape: Qt.PointingHandCursor
                    onClicked: deck.select(lamp.modelData)
                }
            }
        }
    }
    At {
        id: wheel
        region: geo.knob.rect
        readonly property real turn: (geo.knob.minAngle + (geo.knob.maxAngle - geo.knob.minAngle) * deck.info.volume) * Math.PI / 180
        Texture {
            id: pot
            asset: dial.pressed ? "volume_down" : "volume_up"
            mipmap: true
        }
        Texture {
            id: card
            asset: "sweep_knob"
            mipmap: true
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: pot
            property variant sweep: card
            property real angle: wheel.turn
            property real phase: deck.shimmer
            property real intensity: .76
            property point pivot: Qt.point((geo.knob.pivot.x - wheel.x) / width, (geo.knob.pivot.y - wheel.y) / height)
            fragmentShader: "qrc:/shaders/rotor.frag.qsb"
        }
        MouseArea {
            id: dial
            anchors.fill: parent
            enabled: !deck.simulation
            cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            property real startVolume
            property point start
            onPressed: mouse => {
                startVolume = deck.info.volume;
                start = Qt.point(mouse.x, mouse.y);
            }
            onPositionChanged: mouse => {
                if (pressed)
                    deck.volume(startVolume + (start.y - mouse.y + mouse.x - start.x) / (3 * geo.knob.radius));
            }
            onWheel: wheelEvent => {
                const ticks = wheelEvent.angleDelta.y / 120;
                deck.nudge(.02 * ticks);
                wheelEvent.accepted = true;
            }
            Accessible.role: Accessible.Dial
            Accessible.name: "Volume"
            Accessible.description: Math.round(deck.info.volume * 100) + " percent"
            Accessible.onIncreaseAction: deck.nudge(.02)
            Accessible.onDecreaseAction: deck.nudge(-.02)
        }
    }
}
