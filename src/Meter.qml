pragma ComponentBehavior: Bound
import QtQuick

Item {
    id: instrument
    anchors.fill: parent
    required property string side
    readonly property var m: geo.meters[side]
    readonly property bool isLeft: side === "L"
    readonly property real deflection: isLeft ? deck.levels.x : deck.levels.y
    readonly property real angle: m.minAngle + (m.maxAngle - m.minAngle) * deflection
    readonly property real over: isLeft ? deck.peaks.x : deck.peaks.y
    readonly property real radius: m.radius
    readonly property bool awake: deck.info.connected
    readonly property color ink: "#281d15"
    readonly property color red: "#931909"
    At {
        id: recess
        region: instrument.m.rect
        Texture {
            id: scalePaper
            asset: "scale_" + instrument.side
        }
        Texture {
            id: lut
            asset: "lut_tungsten"
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: scalePaper
            property variant tungsten: lut
            property real level: instrument.deflection
            property real peak: instrument.over
            property real drive: instrument.awake ? 1 : .52
            property point bulb: Qt.point((instrument.m.bulb.x - recess.x) / width, (instrument.m.bulb.y - recess.y) / height)
            Behavior on peak {
                enabled: !deck.frozen
                NumberAnimation {
                    duration: 130
                }
            }
            Behavior on drive {
                enabled: !deck.frozen
                NumberAnimation {
                    duration: 280
                }
            }
            fragmentShader: "qrc:/shaders/meter.frag.qsb"
        }
    }
    Repeater {
        model: instrument.m.marks
        delegate: Text {
            required property var modelData
            x: modelData.point.x - width / 2
            y: modelData.point.y - height / 2
            text: modelData.value === -20 ? "−20" : modelData.value === -10 ? "−10" : modelData.value === 1 ? "+1" : Math.abs(modelData.value)
            font.family: "Lato"
            font.pixelSize: Math.round(instrument.radius * .085)
            font.weight: 800
            color: modelData.value >= 0 ? instrument.red : instrument.ink
            rotation: modelData.angle * .83
            renderType: Text.CurveRendering
        }
    }
    Repeater {
        model: instrument.m.percent
        delegate: Text {
            required property var modelData
            x: modelData.point.x - width / 2
            y: modelData.point.y - height / 2
            text: modelData.value
            font.family: "Lato"
            font.weight: 700
            font.pixelSize: Math.round(instrument.radius * .061)
            rotation: modelData.angle * .82
            color: instrument.ink
            renderType: Text.CurveRendering
        }
    }
    At {
        region: instrument.m.vu
        Text {
            anchors.centerIn: parent
            text: "VU"
            font.family: "Lato"
            font.pixelSize: Math.round(parent.height * .75)
            font.letterSpacing: 2.5
            font.weight: 800
            color: instrument.ink
            renderType: Text.CurveRendering
        }
    }
    Repeater {
        model: [instrument.m.channel, instrument.m.percentLabel, instrument.m.unit]
        delegate: At {
            id: smallMark
            required property var modelData
            required property int index
            region: modelData
            Text {
                anchors.centerIn: parent
                text: [instrument.side, "%", "dB"][smallMark.index]
                font.family: "Lato"
                font.pixelSize: Math.round(parent.height * (smallMark.index === 0 ? .70 : .56))
                font.weight: 700
                color: instrument.ink
                renderType: Text.CurveRendering
            }
        }
    }
    // Two independent projections of the same knife-edge mesh. Perspective
    // across the glass shifts the penumbra relative to the indicator. The
    // needle itself always rotates around the measured movement centre.
    At {
        id: shade
        region: instrument.m.pointer
        readonly property real lean: Math.sin(instrument.angle * Math.PI / 180)
        x: box.x + instrument.m.shadow.x + lean * instrument.m.shadow.y * .34
        y: box.y + instrument.m.shadow.y * (.84 + .16 * Math.abs(lean))
        Texture {
            id: mask
            asset: "shadow"
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: mask
            property color tint: "#a12b1809"
            property real textureAmount: 0
            fragmentShader: "qrc:/shaders/tint.frag.qsb"
        }
        transform: Rotation {
            origin.x: instrument.m.pivot.x - shade.box.x
            origin.y: instrument.m.pivot.y - shade.box.y
            angle: instrument.angle
        }
    }
    Plate {
        id: pointer
        asset: "needle"
        region: instrument.m.pointer
        transform: Rotation {
            origin.x: instrument.m.pivot.x - pointer.x
            origin.y: instrument.m.pivot.y - pointer.y
            angle: instrument.angle
        }
    }
    Plate {
        asset: "bearing_" + instrument.side
    }
    At {
        region: instrument.m.rect
        Texture {
            id: specular
            asset: "spec_" + instrument.side
        }
        Texture {
            id: normals
            asset: "normal_" + instrument.side
        }
        Texture {
            id: rough
            asset: "rough_" + instrument.side
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: specular
            property variant normalMap: normals
            property variant roughness: rough
            property real phase: deck.shimmer
            property real level: instrument.deflection
            fragmentShader: "qrc:/shaders/glass.frag.qsb"
        }
    }
    Jewel {
        region: instrument.m.clip
        lit: instrument.over > 0
        lightColor: "#ff2511"
    }
}
