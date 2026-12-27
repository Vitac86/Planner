import QtQuick
import QtQuick.Controls
import "../theme"

// Material's elevated background relies on shaders. A solid surface also
// works on remote desktops and the software Qt Quick renderer.
Menu {
    padding: 4
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontBody
    background: Rectangle {
        implicitWidth: 216
        radius: Theme.radiusSmall
        color: Theme.surface
        border.color: Theme.borderStrong
    }
}
