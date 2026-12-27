import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: panel
    property var vm
    implicitHeight: body.implicitHeight + 2 * Theme.spacingLg
    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: Theme.spacingLg
        spacing: Theme.spacingSm
        Label {
            text: "Резервные копии"
            font.pixelSize: Theme.fontSubtitle
            font.weight: Font.DemiBold
            color: Theme.textPrimary
        }
        Label {
            Layout.fillWidth: true
            text: "В ZIP сохраняются база задач, настройки и черновики. Файлы доступа Google не копируются. Архив не зашифрован."
            color: Theme.textSecondary
            font.pixelSize: Theme.fontBody
            wrapMode: Text.WordWrap
        }
        TextEdit {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            text: panel.vm ? panel.vm.folder : ""
            textFormat: TextEdit.PlainText
            readOnly: true
            selectByMouse: true
            wrapMode: TextEdit.Wrap
            color: Theme.textMuted
            font.pixelSize: Theme.fontCaption + 1
            Accessible.name: "Папка резервных копий"
        }
        RowLayout {
            spacing: Theme.spacingSm
            AppButton {
                objectName: "createProfileBackup"
                text: panel.vm && panel.vm.busy ? "Сохранение…" : "Создать копию"
                variant: "primary"
                enabled: !!panel.vm && !panel.vm.busy
                onClicked: panel.vm.createBackup()
            }
            AppButton {
                text: "Открыть папку"
                variant: "secondary"
                enabled: !!panel.vm && !panel.vm.busy
                onClicked: panel.vm.openFolder()
            }
        }
        Label {
            objectName: "backupStatus"
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            visible: text.length > 0
            text: panel.vm ? panel.vm.message : ""
            textFormat: Text.PlainText
            font.pixelSize: Theme.fontCaption + 1
            wrapMode: Text.Wrap
            color: panel.vm && panel.vm.error ? Theme.danger
                  : panel.vm && panel.vm.busy ? Theme.textMuted : Theme.success
            Accessible.role: Accessible.AlertMessage
        }
    }
}
