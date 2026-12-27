import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: panel
    property var vm
    readonly property bool installable: !!vm && vm.canInstall && vm.availableVersion.length > 0
    implicitHeight: body.implicitHeight + 2 * Theme.spacingLg
    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: Theme.spacingLg
        spacing: Theme.spacingSm
        RowLayout {
            Layout.fillWidth: true
            Label {
                text: "Planner " + (panel.vm ? panel.vm.currentVersion : "")
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                color: Theme.textPrimary
                Layout.fillWidth: true
            }
            AppButton {
                text: "Выпуски на GitHub"
                variant: "ghost"
                enabled: !!panel.vm && !panel.vm.busy
                onClicked: panel.vm.openReleases()
            }
        }
        Label {
            objectName: "updateStatus"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: panel.vm && panel.vm.message ? panel.vm.message
                  : "Проверка обновлений выполняется по запросу."
            textFormat: Text.PlainText
            color: panel.vm && panel.vm.error ? Theme.danger : Theme.textSecondary
            wrapMode: Text.WordWrap
            font.pixelSize: Theme.fontBody
            Accessible.role: Accessible.StaticText
        }
        RowLayout {
            spacing: Theme.spacingSm
            AppButton {
                objectName: "installPlannerUpdate"
                visible: panel.installable
                text: "Обновить и перезапустить"
                variant: "primary"
                enabled: !!panel.vm && !panel.vm.busy
                onClicked: panel.vm.installUpdate()
            }
            AppButton {
                objectName: "checkPlannerUpdates"
                text: panel.installable ? "Проверить ещё раз" : "Проверить обновления"
                enabled: !!panel.vm && !panel.vm.busy
                onClicked: panel.vm.checkUpdates()
            }
        }
    }
}
