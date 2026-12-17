pragma ComponentBehavior: Bound
import QtQuick

Item {
    id: window
    FrameAnimation {
        running: !deck.frozen
        onTriggered: deck.frame(frameTime)
    }
    Item {
        id: stage
        width: geo.size[0]
        height: geo.size[1]
        anchors.centerIn: parent
        scale: Math.min(window.width / width, window.height / height)
        function uvRect(key) {
            const r = geo.rects[key];
            return Qt.vector4d(r.x / width, r.y / height, r.w / width, r.h / height);
        }
        Texture {
            id: backplate
            asset: "back"
            mipmap: true
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: backplate
            property real phase: deck.shimmer
            property vector4d topPlate: stage.uvRect("top_fascia")
            property vector4d receiver: stage.uvRect("lower_fascia")
            fragmentShader: "qrc:/shaders/fascia.frag.qsb"
        }
        Repeater {
            model: geo.labels
            delegate: Legend {
                required property var modelData
                inscription: modelData
            }
        }
        Spool {
            side: "L"
        }
        Spool {
            side: "R"
        }

        Repeater {
            model: geo.counter
            delegate: At {
                id: drum
                required property int index
                required property var modelData
                region: modelData
                clip: true
                readonly property real scaleBy: Math.pow(10, geo.counter.length - 1 - index)
                readonly property real count: deck.time * 10 / scaleBy
                readonly property real fraction: Math.max(0, 1 - (1 - (count % 1)) * scaleBy)
                Repeater {
                    model: 2
                    delegate: Text {
                        required property int index
                        width: drum.width
                        height: drum.height
                        y: height * (index - drum.fraction)
                        text: (Math.floor(drum.count) + index) % 10
                        font.family: "DejaVu Sans Mono"
                        font.bold: true
                        font.pixelSize: Math.round(drum.height * .76)
                        color: drum.index === 3 ? "#ef9364" : "#e7e2d1"
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                        renderType: Text.CurveRendering
                    }
                }
            }
        }
        Repeater {
            model: geo.buttons
            delegate: Transport {
                required property var modelData
                button: modelData
            }
        }
        Meter {
            side: "L"
        }
        Meter {
            side: "R"
        }
        Readout {}
        Controls {}
    }
}
