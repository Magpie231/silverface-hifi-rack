import QtQuick

Item {
    id: spool
    required property string side
    readonly property bool isLeft: side === "L"
    readonly property var reel: geo.reels[side]
    readonly property var center: reel.pivot
    readonly property real radians: (isLeft ? deck.angles.x : deck.angles.y) * Math.PI / 180
    readonly property real radius: isLeft ? deck.radii.x : deck.radii.y
    readonly property var crop: geo.rects[reel.rect]
    readonly property point hub: Qt.point((center.x - crop.x) / crop.w, (center.y - crop.y) / crop.h)

    Plate {
        asset: "rear_" + spool.side
    }
    // Solve the external common tangent to the winding and the first
    // guide. The Mylar plate stretches along its length, never across it.
    Image {
        readonly property var guide: spool.reel.guide
        readonly property real dx: guide.x - spool.center.x
        readonly property real dy: guide.y - spool.center.y
        readonly property real distance: Math.sqrt(dx * dx + dy * dy)
        readonly property real ratio: (spool.radius - spool.reel.guideRadius) / distance
        readonly property real factor: (spool.isLeft ? 1 : -1) * Math.sqrt(Math.max(0, 1 - ratio * ratio))
        readonly property real nx: (dx * ratio - dy * factor) / distance
        readonly property real ny: (dy * ratio + dx * factor) / distance
        readonly property real ex: guide.x + nx * spool.reel.guideRadius
        readonly property real ey: guide.y + ny * spool.reel.guideRadius
        x: spool.center.x + nx * spool.radius
        y: spool.center.y + ny * spool.radius - height / 2
        width: distance * Math.abs(factor)
        height: geo.rects.ribbon.h
        source: "image://plate/ribbon"
        transformOrigin: Item.Left
        rotation: Math.atan2(ey - y - height / 2, ex - x) * 180 / Math.PI
        smooth: true
    }
    At {
        region: spool.reel.rect
        Texture {
            id: oxide
            asset: "pack"
            mipmap: true
        }
        Texture {
            id: winding
            asset: "pack_mask"
            mipmap: true
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: oxide
            property variant ringMask: winding
            property real angle: spool.radians
            property real packRadius: spool.radius / width
            property real texel: 1 / width
            property point pivot: spool.hub
            fragmentShader: "qrc:/shaders/tape.frag.qsb"
        }
        Texture {
            id: metal
            asset: "reel"
            mipmap: true
        }
        Texture {
            id: light
            asset: "sweep_reel"
            mipmap: true
        }
        ShaderEffect {
            anchors.fill: parent
            property variant source: metal
            property variant sweep: light
            property real angle: spool.radians
            property real phase: deck.shimmer
            property point pivot: spool.hub
            property real intensity: .55
            fragmentShader: "qrc:/shaders/rotor.frag.qsb"
        }
    }
}
