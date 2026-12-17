import QtQuick

At {
    id: mark
    required property var inscription
    region: inscription.rect
    Text {
        anchors.fill: parent
        text: mark.inscription.text
        font.family: "Lato"
        font.pixelSize: Math.round(mark.inscription.px)
        font.weight: mark.inscription.weight
        font.letterSpacing: mark.inscription.spacing
        fontSizeMode: Text.HorizontalFit
        minimumPixelSize: 8
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: mark.inscription.align === "left" ? Text.AlignLeft : mark.inscription.align === "right" ? Text.AlignRight : Text.AlignHCenter
        color: ({
                "white": "#e5dfca",
                "alum": "#bebcad",
                "glass": "#babba8",
                "brand": "#17191a",
                "ink": "#1f2122"
            })[mark.inscription.style]
        style: mark.inscription.style === "glass" ? Text.Normal : Text.Sunken
        styleColor: mark.inscription.style === "ink" || mark.inscription.style === "brand" ? "#58fffbf2" : "#72000000"
        renderType: Text.CurveRendering
    }
}
