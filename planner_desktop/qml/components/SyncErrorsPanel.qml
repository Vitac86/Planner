import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

ColumnLayout {
    id: panel
    property var vm
    property var settingsModel
    readonly property bool dailyEditorOpen: !!dailyEditor.item && dailyEditor.item.visible
    signal seriesRequested()
    visible: !!vm && vm.hasErrors
    spacing: Theme.spacingMd

    Label {
        text: "Не удалось синхронизировать"
        font.pixelSize: Theme.fontBody
        font.family: Theme.fontFamily
        font.bold: true
        color: Theme.textPrimary
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }

    Label {
        visible: text.length > 0
        text: panel.vm ? panel.vm.cycleErrorReason : ""
        font.pixelSize: Theme.fontBody
        font.family: Theme.fontFamily
        color: Theme.textSecondary
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }

    AppButton {
        text: "Подключить Google заново"
        visible: !!panel.vm && panel.vm.reconnectNeeded
        enabled: !!panel.settingsModel && panel.settingsModel.connectEnabled
        onClicked: panel.settingsModel.connectGoogle()
    }

    Label {
        visible: !!panel.vm && panel.vm.reconnectNeeded
                 && !!panel.settingsModel && !panel.settingsModel.hasClientSecret
        text: "Сначала добавьте файл подключения Google — путь указан в разделе подключения."
        font.pixelSize: Theme.fontCaption
        font.family: Theme.fontFamily
        color: Theme.textSecondary
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }

    Label {
        visible: text.length > 0
        text: panel.vm ? panel.vm.errorText : ""
        color: Theme.danger
        font.pixelSize: Theme.fontBody
        font.family: Theme.fontFamily
        textFormat: Text.PlainText
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }

    Loader {
        id: dailyEditor
        active: false
        sourceComponent: DailyTasksDialog { objectName: "syncDailyEditor" }
    }

    Repeater {
        model: panel.vm ? panel.vm.rows : []
        delegate: Rectangle {
            id: errorCard
            required property var modelData
            property string choice: ""
            Layout.fillWidth: true
            implicitHeight: cardContent.implicitHeight + 2 * Theme.spacingMd
            radius: Theme.radiusSmall
            color: Theme.surface
            border.color: Theme.border

            ColumnLayout {
                id: cardContent
                anchors.fill: parent
                anchors.margins: Theme.spacingMd
                spacing: Theme.spacingSm

                Label {
                    text: errorCard.modelData.title
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    font.bold: true
                    color: Theme.textPrimary
                    textFormat: Text.PlainText
                    wrapMode: Text.WrapAnywhere
                    Layout.fillWidth: true
                }
                Label {
                    text: errorCard.modelData.action + " · " + errorCard.modelData.statusText
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
                Label {
                    visible: text.length > 0
                    text: errorCard.modelData.taskState
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
                Label {
                    text: errorCard.modelData.reason + " " + errorCard.modelData.hint
                    textFormat: Text.PlainText
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                Label {
                    text: errorCard.modelData.conflictText || ""
                    visible: text.length > 0
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
                Flow {
                    visible: !!errorCard.modelData.conflictText
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    enabled: !!panel.vm && !panel.vm.busy
                    AppButton {
                        objectName: "resolveLocal_" + errorCard.modelData.operationId
                        text: "Оставить Planner"
                        variant: errorCard.choice === "local" ? "primary" : "secondary"
                        onClicked: errorCard.choice = "local"
                    }
                    AppButton {
                        objectName: "resolveGoogle_" + errorCard.modelData.operationId
                        text: "Принять Google"
                        variant: errorCard.choice === "google" ? "primary" : "secondary"
                        onClicked: errorCard.choice = "google"
                    }
                    AppButton {
                        objectName: "resolveSubmit_" + errorCard.modelData.operationId
                        text: "Применить выбор"
                        enabled: errorCard.choice.length > 0
                        onClicked: panel.vm.resolveConflict(errorCard.modelData.operationId,
                                                            errorCard.choice)
                    }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    AppButton {
                        objectName: "syncOpen_" + errorCard.modelData.operationId
                        text: errorCard.modelData.dailyUid ? "Открыть регулярное дело" : "Открыть задачу"
                        visible: errorCard.modelData.canOpen
                        onClicked: {
                            if (errorCard.modelData.dailyUid) {
                                dailyEditor.active = true
                                dailyEditor.item.openList()
                                dailyEditor.item.startEdit(errorCard.modelData.dailyUid)
                            } else panel.vm.openTask(errorCard.modelData.taskUid)
                        }
                    }
                    AppButton {
                        text: "Повторить отправку"
                        visible: errorCard.modelData.canRetry
                        enabled: !!panel.vm && !panel.vm.busy
                                 && !!panel.settingsModel && panel.settingsModel.manualSyncEnabled
                        onClicked: {
                            if (errorCard.modelData.dailyUid)
                                panel.vm.retryPublication(errorCard.modelData.dailyUid,
                                                          errorCard.modelData.revision)
                            else panel.vm.retryOperation(errorCard.modelData.operationId)
                        }
                    }
                }
            }
        }
    }

    Label {
        visible: !!panel.vm && panel.vm.rows.some(row => !!row.dailyUid)
        text: "Если опубликованное дело изменилось в Google, отключение публикации сохранит его там."
        font.pixelSize: Theme.fontCaption
        font.family: Theme.fontFamily
        color: Theme.textMuted
        wrapMode: Text.WordWrap
        Layout.fillWidth: true
    }
    AppButton {
        text: "Проверить повторы"
        iconName: "repeat"
        onClicked: panel.seriesRequested()
    }
}
