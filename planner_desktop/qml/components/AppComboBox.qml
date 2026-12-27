import QtQuick
import QtQuick.Controls.Basic as B
import "../theme"

// Basic supplies a solid popup even when software rendering is active.
B.ComboBox {
    id: box
    implicitHeight: 38
    font.family: Theme.fontFamily
    font.pixelSize: Theme.fontBody
    leftPadding: 12
    rightPadding: 28
    delegate: B.ItemDelegate {
        id: choice
        required property int index
        width: box.width - 2
        implicitHeight: 38
        highlighted: index === box.highlightedIndex
        contentItem: Text {
            text: box.textAt(choice.index)
            textFormat: Text.PlainText
            color: choice.highlighted ? Theme.accent : Theme.textPrimary
            font: box.font
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            color: choice.highlighted ? Theme.accentSoft : Theme.surface
        }
    }
    background: Rectangle {
        radius: Theme.radiusSmall
        color: box.hovered ? Theme.surfaceHover : Theme.surface
        border.color: box.activeFocus ? Theme.accent : Theme.borderStrong
    }
    indicator: AppIcon {
        name: box.popup.visible ? "chevron-up" : "chevron-down"
        size: 14
        color: Theme.textMuted
        x: box.width - 24
        anchors.verticalCenter: parent.verticalCenter
    }
}
