import QtQuick

// Components use stage-space coordinates exclusively. 'geo' is the
// normalized camera manifest scaled once by the C++ loader.
Item {
    required property string region
    readonly property var box: geo.rects[region]
    x: box.x
    y: box.y
    width: box.w
    height: box.h
}
