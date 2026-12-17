import QtQuick

At {
    id: jewel
    required property color lightColor
    required property bool lit
    opacity: lit ? 1 : 0
    Behavior on opacity {
        enabled: !deck.frozen
        NumberAnimation {
            duration: 72
        }
    }
    Texture {
        id: emitter
        asset: "filament"
    }
    ShaderEffect {
        anchors.fill: parent
        property variant source: emitter
        property color tint: jewel.lightColor
        property real textureAmount: 0
        fragmentShader: "qrc:/shaders/tint.frag.qsb"
    }
}
