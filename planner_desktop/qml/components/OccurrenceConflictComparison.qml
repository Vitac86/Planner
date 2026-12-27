import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

GridLayout {
    id: comparison
    property var localData: ({})
    property var googleData: ({})
    columns: width < 560 ? 1 : 2
    columnSpacing: Theme.spacingMd
    rowSpacing: Theme.spacingMd

    Panel {
        Layout.fillWidth: true
        implicitHeight: localInfo.implicitHeight + 2 * Theme.spacingMd
        ColumnLayout {
            id: localInfo
            anchors.fill: parent
            anchors.margins: Theme.spacingMd
            Label { text: "Planner"; font.weight: Font.DemiBold }
            Label {
                textFormat: Text.PlainText
                maximumLineCount: 4
                elide: Text.ElideRight
                text: comparison.localData.title || "—"
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: comparison.localData.schedule || ""
                color: Theme.textSecondary
            }
        }
    }
    Panel {
        Layout.fillWidth: true
        implicitHeight: googleInfo.implicitHeight + 2 * Theme.spacingMd
        ColumnLayout {
            id: googleInfo
            anchors.fill: parent
            anchors.margins: Theme.spacingMd
            Label { text: "Google"; font.weight: Font.DemiBold }
            Label {
                textFormat: Text.PlainText
                maximumLineCount: 4
                elide: Text.ElideRight
                text: comparison.googleData.title || "—"
                wrapMode: Text.Wrap
                Layout.fillWidth: true
            }
            Label {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                text: comparison.googleData.schedule || ""
                color: Theme.textSecondary
            }
        }
    }
}
