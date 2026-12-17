import QtQuick

Image {
    required property string asset
    visible: false
    source: "image://plate/" + asset
    asynchronous: false
    smooth: true
}
