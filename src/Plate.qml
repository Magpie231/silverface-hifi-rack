import QtQuick

At {
    id: root
    required property string asset
    region: geo.plates[asset]
    Image {
        anchors.fill: parent
        source: "image://plate/" + root.asset
        smooth: true
        asynchronous: false
        mipmap: true
    }
}
