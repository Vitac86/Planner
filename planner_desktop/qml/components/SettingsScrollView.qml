import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as B

import "../theme"

// При Tab / Shift+Tab прокручиваем форму до поля, включая вложенные
// контролы. Фокус в шапке, кнопках диалога или его поповерах не влияет.
ScrollView {
    id: scroll
    clip: true
    contentWidth: availableWidth
    ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
    ScrollBar.vertical: B.ScrollBar {
        id: bar
        policy: scroll.contentHeight > scroll.availableHeight ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
        padding: 1
        implicitWidth: 8
        height: scroll.availableHeight
        x: scroll.width - width
        background: null
        contentItem: Rectangle {
            radius: width / 2
            color: bar.hovered || bar.pressed ? Theme.textMuted : Theme.borderStrong
        }
    }

    function revealFocus() {
        const win = scroll.Window.window
        const field = win ? win.activeFocusItem : null
        if (!field || !scroll.visible || field === scroll.contentItem)
            return
        let node = field
        while (node && node !== scroll.contentItem)
            node = node.parent
        if (!node)
            return
        const top = field.mapToItem(scroll, 0, 0).y
        const bottom = top + field.height
        if (top < 0 || bottom > availableHeight) {
            const shift = top < 0 ? top - 4 : bottom - availableHeight + 4
            contentItem.contentY = Math.max(0, Math.min(contentHeight - availableHeight,
                                                      contentItem.contentY + shift))
        }
    }

    Connections {
        target: scroll.Window.window
        enabled: scroll.visible
        function onActiveFocusItemChanged() { Qt.callLater(scroll.revealFocus) }
    }
}
