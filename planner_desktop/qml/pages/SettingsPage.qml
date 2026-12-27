import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"
import "../theme"

SettingsLayout {
    id: page
    objectName: "settingsPage"
    // В TemplateEditorDialog свойство settingsVm перекрывает имя объекта контекста.
    readonly property var settingsModel: settingsVm
    property bool showSeriesDetails: false
    syncAlert: (!!syncErrorsPanel.vm && syncErrorsPanel.vm.hasErrors)
               || settingsVm.lastSyncError.length > 0 || settingsVm.terminalOpsCount > 0
    seriesAlert: settingsVm.conflictedSeriesCount > 0 || settingsVm.terminalSeriesOpsCount > 0
                 || settingsVm.unresolvedOccurrenceQuarantineCount > 0
                 || settingsVm.terminalOccurrenceOpsCount > 0 || settingsVm.failedResolutionCount > 0
                 || settingsVm.conflictRemoteSplitCount > 0 || settingsVm.terminalRemoteSplitCount > 0
    readonly property bool dialogsOpen: syncErrorsPanel.dailyEditorOpen || tagDeleteDialog.visible || templateDeleteDialog.visible
                                        || templateEditor.visible || occurrenceConflictDialog.visible
                                        || keepPlannerOccurrenceConfirm.visible || remoteSplitRecoveryDialog.visible

    // Счётчики очереди могли измениться на других страницах.
    onVisibleChanged: if (visible) settingsVm.refresh()

    function scrollToTemplates() {
        showSection(SettingsLayout.Tasks, templateManagement)
    }

    function scrollToGoogleSeries() {
        showSection(SettingsLayout.Series, googleSeriesCatalog)
    }

    function scrollToSync() {
        showSection(SettingsLayout.Sync)
    }

    // Карточка «иконка + название настройки + значение».
    component SettingRow: Panel {
        property string name: ""
        property string value: ""
        property string iconName: "info"

        Layout.fillWidth: true
        implicitHeight: settingRow.implicitHeight + 2 * Theme.spacingLg

        RowLayout {
            id: settingRow
            anchors.fill: parent
            anchors.margins: Theme.spacingLg
            spacing: Theme.spacingMd

            Rectangle {
                implicitWidth: 36
                implicitHeight: 36
                radius: Theme.radiusSmall + 2
                color: Theme.surfaceMuted
                border.color: Theme.border
                border.width: 1
                Layout.alignment: Qt.AlignTop
                AppIcon {
                    anchors.centerIn: parent
                    name: iconName
                    color: Theme.textSecondary
                    size: 18
                }
            }

            ColumnLayout {
                spacing: 3
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                Label {
                    text: name
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    wrapMode: Text.WordWrap
                }
                TextEdit {
                    text: value
                    textFormat: TextEdit.PlainText
                    readOnly: true
                    selectByMouse: true
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textPrimary
                    wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }
    }

    ColumnLayout {
        width: page.columnWidth
        x: (page.width - width) / 2
        spacing: Theme.spacingLg

        Item { implicitHeight: 1; Layout.fillWidth: true }

        PreferencesPanel {
            visible: page.section === SettingsLayout.General
            Layout.fillWidth: true
            vm: typeof prefsVm !== "undefined" ? prefsVm : null
        }

        UpdatePanel {
            vm: typeof updateVm !== "undefined" ? updateVm : null
            visible: page.section === SettingsLayout.Data && !!vm
            Layout.fillWidth: true
        }

        BackupPanel {
            objectName: "settingsBackupPanel"
            vm: typeof backupVm !== "undefined" ? backupVm : null
            visible: page.section === SettingsLayout.Data && !!vm && !!vm.folder
            Layout.fillWidth: true
        }

        SettingRow {
            visible: page.section === SettingsLayout.Data
            name: "Режим приложения"
            value: settingsVm.appMode
            iconName: "sparkle"
        }

        SettingRow {
            visible: page.section === SettingsLayout.Data
            name: "База данных Planner на этом компьютере"
            value: settingsVm.dbPath
            iconName: "note"
        }

        Panel {
            objectName: "settingsTagManagement"
            visible: page.section === SettingsLayout.Tasks
            Layout.fillWidth: true
            implicitHeight: tagColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: tagColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    AppIcon { name: "flag"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Теги"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                        }
                        Label {
                            text: settingsVm.tagNote
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                    Badge { text: String(settingsVm.tagCount) }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    AppTextField {
                        id: createTagField
                        objectName: "settingsCreateTagField"
                        Layout.fillWidth: true
                        placeholderText: "Новый тег, например «Работа»"
                        Accessible.name: "Название нового локального тега"
                        onAccepted: {
                            if (settingsVm.createTag(text)) text = ""
                        }
                    }
                    AppButton {
                        text: "Создать"
                        iconName: "plus"
                        variant: "secondary"
                        enabled: !settingsVm.tagBusy && createTagField.text.trim().length > 0
                        Accessible.name: "Создать локальный тег"
                        onClicked: if (settingsVm.createTag(createTagField.text))
                                       createTagField.text = ""
                    }
                }

                Label {
                    visible: settingsVm.tagError.length > 0
                    text: settingsVm.tagError
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.AlertMessage
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    visible: settingsVm.tagCount > 0
                    Repeater {
                        model: settingsVm.tags
                        delegate: Rectangle {
                            id: tagRow
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: rowContent.implicitHeight + 2 * Theme.spacingSm
                            radius: Theme.radiusSmall
                            color: Theme.surfaceMuted
                            border.color: Theme.border
                            border.width: 1

                            RowLayout {
                                id: rowContent
                                anchors.fill: parent
                                anchors.margins: Theme.spacingSm
                                spacing: Theme.spacingSm
                                AppTextField {
                                    id: tagNameField
                                    objectName: "settingsTagName_" + tagRow.modelData.id
                                    Layout.fillWidth: true
                                    onTextEdited: settingsVm.clearTagError()
                                    text: tagRow.modelData.name
                                    onAccepted: if (text.trim() && text !== tagRow.modelData.name)
                                                    settingsVm.renameTag(tagRow.modelData.id, text)
                                    Keys.onEscapePressed: text = tagRow.modelData.name
                                    Accessible.name: "Название тега «" + tagRow.modelData.name + "»"
                                }
                                Badge {
                                    text: tagRow.modelData.taskCount + " "
                                          + Theme.plural(tagRow.modelData.taskCount,
                                                         "задача", "задачи", "задач")
                                }
                                AppButton {
                                    enabled: !settingsVm.tagBusy && tagNameField.text.trim().length > 0
                                             && tagNameField.text !== tagRow.modelData.name
                                    text: page.compact ? "" : "Сохранить"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Сохранить название тега (Enter)"
                                    iconName: "edit"
                                    variant: "ghost"
                                    Accessible.name: "Переименовать тег «" + tagRow.modelData.name + "»"
                                    onClicked: settingsVm.renameTag(
                                        tagRow.modelData.id, tagNameField.text)
                                }
                                IconButton {
                                    iconName: "trash"
                                    tip: "Удалить тег «" + tagRow.modelData.name + "»"
                                    Accessible.name: tip
                                    onClicked: tagDeleteDialog.openFor(String(tagRow.modelData.id))
                                }
                            }
                        }
                    }
                }

                Label {
                    visible: settingsVm.tagCount === 0
                    text: "Добавьте свои теги, например «Работа», «Звонки» или «Жду ответа»."
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
            }
        }

        // ---- Шаблоны задач (Phase 3.2A) ----
        Panel {
            id: templateManagement
            objectName: "settingsTemplateManagement"
            visible: page.section === SettingsLayout.Tasks
            Layout.fillWidth: true
            implicitHeight: templateColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: templateColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    AppIcon { name: "template"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Шаблоны"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                        }
                        Label {
                            text: "Шаблон заполняет поля новой задачи. Изменения шаблона не затронут уже созданные задачи."
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                    Badge { text: String(settingsVm.templateCount) }
                    AppButton {
                        objectName: "createTemplateButton"
                        text: page.columnWidth < 540 ? "Создать" : "Создать шаблон"
                        iconName: "plus"
                        variant: "secondary"
                        enabled: !settingsVm.templateBusy
                        Accessible.name: "Создать шаблон задачи"
                        onClicked: templateEditor.openForCreate()
                    }
                }

                Label {
                    visible: !templateEditor.visible && settingsVm.templateError.length > 0
                    text: settingsVm.templateError
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.danger
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    Accessible.role: Accessible.AlertMessage
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    visible: settingsVm.templateCount > 0
                    Repeater {
                        model: settingsVm.templates
                        delegate: Rectangle {
                            id: templateRow
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: templateRowContent.implicitHeight
                                            + 2 * Theme.spacingSm
                            radius: Theme.radiusSmall
                            color: Theme.surfaceMuted
                            border.color: Theme.border
                            border.width: 1

                            RowLayout {
                                id: templateRowContent
                                anchors.fill: parent
                                anchors.margins: Theme.spacingSm
                                spacing: Theme.spacingSm

                                AppIcon {
                                    name: templateRow.modelData.isRecurring
                                          ? "repeat" : "template"
                                    size: 15
                                    color: templateRow.modelData.isRecurring
                                           ? Theme.accent : Theme.textSecondary
                                }
                                ColumnLayout {
                                    spacing: 0
                                    Layout.fillWidth: true
                                    Label {
                                        text: templateRow.modelData.name
                                        font.pixelSize: Theme.fontBody
                                        font.family: Theme.fontFamily
                                        font.weight: Font.Medium
                                        color: Theme.textPrimary
                                        elide: Text.ElideRight
                                        Layout.fillWidth: true
                                    }
                                    Label {
                                        text: templateRow.modelData.kindLabel
                                        font.pixelSize: Theme.fontCaption - 1
                                        font.family: Theme.fontFamily
                                        color: Theme.textMuted
                                    }
                                }
                                AppButton {
                                    text: page.compact ? "" : "Изменить"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Изменить шаблон"
                                    iconName: "edit"
                                    variant: "ghost"
                                    enabled: !settingsVm.templateBusy
                                    Accessible.name: "Изменить шаблон «"
                                        + templateRow.modelData.name + "»"
                                    onClicked: templateEditor.openForEdit(
                                        templateRow.modelData.uid)
                                }
                                AppButton {
                                    text: page.compact ? "" : "Дублировать"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Дублировать шаблон"
                                    iconName: "plus"
                                    variant: "ghost"
                                    enabled: !settingsVm.templateBusy
                                    Accessible.name: "Дублировать шаблон «"
                                        + templateRow.modelData.name + "»"
                                    onClicked: settingsVm.duplicateTemplate(
                                        templateRow.modelData.uid)
                                }
                                IconButton {
                                    iconName: "trash"
                                    tip: "Удалить шаблон «"
                                         + templateRow.modelData.name + "»"
                                    Accessible.name: tip
                                    onClicked: templateDeleteDialog.openFor(
                                        templateRow.modelData.uid)
                                }
                            }
                        }
                    }
                }

                Label {
                    visible: settingsVm.templateCount === 0
                    text: "Сохраните частую задачу, например еженедельный отчёт. Шаблоны доступны только в Planner."
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }
            }
        }

        // ---- Локальные серии: диагностика (Phase 3.2A) ----
        Panel {
            objectName: "settingsSeriesDiagnostics"
            visible: page.section === SettingsLayout.Series
            Layout.fillWidth: true
            implicitHeight: seriesColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: seriesColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    AppIcon { name: "repeat"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Локальные серии"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                        }
                        Label {
                            text: settingsVm.seriesNote
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                    }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    Badge {
                        text: "Активных серий: " + settingsVm.activeSeriesCount
                        fg: Theme.accent
                        bg: Theme.accentSoft
                    }
                    Badge {
                        text: "Экземпляров: " + settingsVm.seriesOccurrenceCount
                    }
                    Badge {
                        text: "Исключений: " + settingsVm.seriesExceptionCount
                    }
                    Badge {
                        text: "Запланировано до " + settingsVm.materializationHorizonText
                    }
                }
            }
        }

        AppButton {
            objectName: "seriesDetailsButton"
            visible: page.section === SettingsLayout.Series
            text: page.showSeriesDetails ? "Скрыть подробности" : "Показать все сведения о сериях"
            iconName: page.showSeriesDetails ? "chevron-up" : "chevron-down"
            variant: "ghost"
            onClicked: page.showSeriesDetails = !page.showSeriesDetails
        }

        // ---- Explicit linked Google series diagnostics (Phase 3.2B2) ----
        Panel {
            id: linkedGoogleSeries
            objectName: "settingsLinkedGoogleSeries"
            visible: page.section === SettingsLayout.Series
                     && (page.showSeriesDetails || settingsVm.linkedSeriesRows.length > 0 || page.seriesAlert)
            Layout.fillWidth: true
            implicitHeight: linkedGoogleSeriesColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: linkedGoogleSeriesColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    AppIcon { name: "repeat"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Связанные серии Google"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                        Label {
                            text: settingsVm.linkedSeriesNote
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                Flow {
                    visible: page.showSeriesDetails || page.seriesAlert
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    Badge { text: "Связано: " + settingsVm.linkedSeriesCount }
                    Badge { text: "Создание: " + settingsVm.pendingSeriesCreateCount }
                    Badge { text: "Обновление: " + settingsVm.pendingSeriesUpdateCount }
                    Badge { text: "Удаление: " + settingsVm.pendingSeriesDeleteCount }
                    Badge { text: "Конфликты: " + settingsVm.conflictedSeriesCount }
                    Badge { text: "Удалено в Google: " + settingsVm.remoteDeletedSeriesCount }
                    Badge { text: "Ошибки: " + settingsVm.terminalSeriesOpsCount }
                    Badge { text: "Экземпляры в карантине: "
                                  + settingsVm.quarantinedSeriesInstanceCount }
                    Badge { text: "Решений ожидает: "
                                  + settingsVm.pendingResolutionCount }
                    Badge { text: "Решений с ошибкой: "
                                  + settingsVm.failedResolutionCount }
                    Badge { text: "Решений устарело: "
                                  + settingsVm.supersededResolutionCount }
                }

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    visible: settingsVm.linkedSeriesRows.length > 0
                    Repeater {
                        model: settingsVm.linkedSeriesRows
                        delegate: Rectangle {
                            id: linkedSeriesRow
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: linkedSeriesRowColumn.implicitHeight
                                            + 2 * Theme.spacingSm
                            radius: Theme.radiusSmall
                            color: Theme.surfaceMuted
                            border.color: Theme.border
                            border.width: 1
                            Accessible.name: modelData.title + ". " + modelData.statusText

                            ColumnLayout {
                                id: linkedSeriesRowColumn
                                anchors.fill: parent
                                anchors.margins: Theme.spacingSm
                                spacing: 2
                                Label {
                                    text: linkedSeriesRow.modelData.title
                                    font.pixelSize: Theme.fontBody
                                    font.family: Theme.fontFamily
                                    font.weight: Font.Medium
                                    color: Theme.textPrimary
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                }
                                Label {
                                    text: linkedSeriesRow.modelData.statusText
                                          + (linkedSeriesRow.modelData.pendingOperation
                                             ? " · операция: "
                                               + linkedSeriesRow.modelData.pendingOperation
                                             : "")
                                    font.pixelSize: Theme.fontCaption
                                    font.family: Theme.fontFamily
                                    color: Theme.textSecondary
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                }
                                Label {
                                    visible: linkedSeriesRow.modelData.lastError.length > 0
                                    text: linkedSeriesRow.modelData.lastError
                                    font.pixelSize: Theme.fontCaption
                                    font.family: Theme.fontFamily
                                    color: Theme.danger
                                    Layout.fillWidth: true
                                    wrapMode: Text.WordWrap
                                    Accessible.role: Accessible.AlertMessage
                                }
                            }
                        }
                    }
                }

                Label {
                    visible: settingsVm.linkedSeriesRows.length === 0
                    text: "Связанных серий пока нет. Подключение выполняется "
                          + "из редактора локальной серии."
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                }
            }
        }

        // ---- Linked Google occurrence exceptions (Phase 3.2B3B) ----
        Panel {
            id: occurrenceSyncPanel
            objectName: "settingsOccurrenceSync"
            visible: page.section === SettingsLayout.Series
                     && (page.showSeriesDetails || settingsVm.quarantinedOccurrenceRows.length > 0
                         || settingsVm.terminalOccurrenceOpsCount > 0)
            Layout.fillWidth: true
            implicitHeight: occurrenceSyncColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: occurrenceSyncColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                Label {
                    text: "Отдельные события в сериях Google"
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontSubtitle
                    font.family: Theme.fontFamily
                    font.weight: Font.DemiBold
                    color: Theme.textPrimary
                    Layout.fillWidth: true
                    Accessible.name: text
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    Badge { text: "Изменений: " + settingsVm.pendingOccurrenceUpdateCount }
                    Badge { text: "Отмен: " + settingsVm.pendingOccurrenceCancelCount }
                    Badge { text: "Ошибок: " + settingsVm.terminalOccurrenceOpsCount }
                    Badge { text: "Требуют проверки: " + settingsVm.unresolvedOccurrenceQuarantineCount }
                    Badge { text: "Отменено в Google: " + settingsVm.remoteCancelledOccurrenceCount }
                    Badge { text: "Обработано: " + settingsVm.resolvedOccurrenceHistoryCount }
                    Badge { text: "Исключений: " + settingsVm.linkedOccurrenceExceptionCount }
                }
                Repeater {
                    model: settingsVm.quarantinedOccurrenceRows
                    delegate: QuarantinedOccurrenceRow {
                        required property var modelData
                        Layout.fillWidth: true
                        occurrence: modelData
                        onResolveRequested: occurrence => {
                            occurrenceConflictDialog.conflictData = occurrence
                            occurrenceConflictDialog.open()
                        }
                    }
                }
                Label {
                    visible: settingsVm.quarantinedOccurrenceRows.length === 0
                    text: "Все изменения проверены."
                    color: Theme.textMuted
                    Layout.fillWidth: true
                }
            }
        }

        OccurrenceConflictDialog {
            id: occurrenceConflictDialog
            objectName: "occurrenceConflictDialog"
            onUseGoogleRequested: changeId => settingsVm.useGoogleOccurrence(changeId)
            onKeepPlannerRequested: changeId => keepPlannerOccurrenceConfirm.openFor(String(changeId))
            onKeepBothRequested: changeId => settingsVm.keepBothOccurrence(changeId)
        }

        ConfirmDialog {
            id: keepPlannerOccurrenceConfirm
            objectName: "keepPlannerOccurrenceConfirm"
            headerText: "Оставить версию Planner?"
            message: "При следующей синхронизации версия Planner заменит текущую версию в Google."
            confirmText: "Оставить Planner"
            onConfirmed: uid => {
                settingsVm.keepPlannerOccurrence(Number(uid), true)
                occurrenceConflictDialog.close()
            }
        }

        // ---- Explicit conflict resolution history (Phase 3.2B3A) ----
        Panel {
            id: conflictResolutionPanel
            objectName: "settingsConflictResolutions"
            visible: page.section === SettingsLayout.Series
                     && (page.showSeriesDetails || settingsVm.resolutionHistoryRows.length > 0)
            Layout.fillWidth: true
            implicitHeight: conflictResolutionColumn.implicitHeight
                            + 2 * Theme.spacingLg

            ColumnLayout {
                id: conflictResolutionColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    AppIcon { name: "edit"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Разрешение конфликтов серий"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                        Label {
                            text: settingsVm.conflictResolutionNote
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                ConflictResolutionHistory {
                    Layout.fillWidth: true
                    rows: settingsVm.resolutionHistoryRows
                }
            }
        }

        // ---- Remote "this and future" split plans (Phase 3.2B3C1) ----
        Panel {
            id: remoteSplitPanel
            objectName: "settingsRemoteSplits"
            visible: page.section === SettingsLayout.Series
                     && (page.showSeriesDetails || settingsVm.remoteSplitRows.length > 0)
            Layout.fillWidth: true
            implicitHeight: remoteSplitColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: remoteSplitColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    AppIcon { name: "repeat"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            text: "Разделение связанных серий «этот и будущие»"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                        Label {
                            text: settingsVm.remoteSplitNote
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                        }
                    }
                }

                Flow {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    Badge { text: "Активных: " + settingsVm.activeRemoteSplitCount }
                    Badge { text: "Частичных: " + settingsVm.partialRemoteSplitCount }
                    Badge {
                        text: "Конфликтов: " + settingsVm.conflictRemoteSplitCount
                        fg: settingsVm.conflictRemoteSplitCount > 0
                            ? Theme.danger : Theme.textSecondary
                        bg: settingsVm.conflictRemoteSplitCount > 0
                            ? Theme.dangerSoft : Theme.surfaceHover
                    }
                    Badge {
                        text: "Ошибок: " + settingsVm.terminalRemoteSplitCount
                        fg: settingsVm.terminalRemoteSplitCount > 0
                            ? Theme.danger : Theme.textSecondary
                        bg: settingsVm.terminalRemoteSplitCount > 0
                            ? Theme.dangerSoft : Theme.surfaceHover
                    }
                    Badge { text: "Завершено/откачено: " + settingsVm.completedRemoteSplitCount }
                }

                RemoteSeriesSplitHistory {
                    Layout.fillWidth: true
                    rows: settingsVm.remoteSplitRows
                    onRecoveryRequested: plan => remoteSplitRecoveryDialog.openFor(plan)
                }
            }
        }

        RemoteSeriesSplitRecoveryDialog {
            id: remoteSplitRecoveryDialog
            objectName: "remoteSplitRecoveryDialog"
            vm: settingsVm
        }

        // ---- Read-only Google recurring-master catalog (Phase 3.2B1/B2) ----
        Panel {
            id: googleSeriesCatalog
            objectName: "settingsGoogleSeriesCatalog"
            visible: page.section === SettingsLayout.Series
            Layout.fillWidth: true
            implicitHeight: googleSeriesColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: googleSeriesColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: Theme.spacingSm
                    AppIcon { name: "repeat"; size: 20; color: Theme.accent }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 2
                        Label {
                            text: "Повторяющиеся серии Google"
                            font.pixelSize: Theme.fontSubtitle
                            font.family: Theme.fontFamily
                            font.weight: Font.DemiBold
                            color: Theme.textPrimary
                            wrapMode: Text.WordWrap
                            Layout.fillWidth: true
                        }
                        Label {
                            text: page.showSeriesDetails ? settingsVm.externalSeriesNote
                                  : "Здесь можно проверить правила повторения событий из календаря."
                            font.pixelSize: Theme.fontCaption
                            font.family: Theme.fontFamily
                            color: Theme.textMuted
                            wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                        }
                    }
                }

                Flow {
                    visible: page.showSeriesDetails || settingsVm.externalSeriesRows.length > 0
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    Badge { text: "Активных: " + settingsVm.externalActiveSeriesCount }
                    Badge {
                        text: "Не поддерживается: " + settingsVm.externalUnsupportedSeriesCount
                        fg: Theme.warningText
                        bg: Theme.warningSoft
                    }
                    Badge { text: "Отменённых: " + settingsVm.externalCancelledSeriesCount }
                    Badge {
                        text: "Возможных старых импортов: "
                              + settingsVm.possibleLegacyMasterImportCount
                    }
                }

                Label {
                    visible: page.showSeriesDetails || settingsVm.externalSeriesRows.length > 0
                    text: "Последнее обновление каталога: "
                          + settingsVm.externalSeriesLastRefresh
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }

                Repeater {
                    model: settingsVm.externalSeriesRows
                    delegate: ExternalSeriesRow {
                        required property var modelData
                        seriesData: modelData
                        compact: page.compact
                    }
                }

                Label {
                    visible: settingsVm.externalSeriesRows.length === 0
                    text: "Серии ещё не обнаружены. Каталог заполняется только "
                          + "после синхронизации."
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }

        // ---- Статус очереди Calendar-синхронизации ----
        SyncErrorsPanel {
            id: syncErrorsPanel
            visible: page.section === SettingsLayout.Sync && !!vm && vm.hasErrors
            Layout.fillWidth: true
            vm: typeof syncErrorsVm !== "undefined" ? syncErrorsVm : null
            settingsModel: settingsVm
            onSeriesRequested: page.showSection(SettingsLayout.Series)
        }

        Panel {
            objectName: "settingsSyncPanel"
            visible: page.section === SettingsLayout.Sync
            Layout.fillWidth: true
            implicitHeight: syncColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: syncColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: Theme.spacingSm

                    Rectangle {
                        implicitWidth: 36
                        implicitHeight: 36
                        radius: Theme.radiusSmall + 2
                        color: Theme.accentSoft
                        AppIcon {
                            anchors.centerIn: parent
                            name: "refresh"
                            color: Theme.accent
                            size: 18
                        }
                    }
                    Label {
                        text: "Google Calendar"
                        font.pixelSize: Theme.fontSubtitle
                        font.family: Theme.fontFamily
                        font.weight: Font.DemiBold
                        color: Theme.textPrimary
                        Layout.alignment: Qt.AlignVCenter
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        wrapMode: Text.WordWrap
                    }
                    Badge {
                        text: settingsVm.googleConnected ? "Подключён" : "Не подключён"
                        fg: settingsVm.googleConnected ? Theme.success : Theme.textSecondary
                        bg: settingsVm.googleConnected ? Theme.successSoft : Theme.surfaceMuted
                    }
                }

                Label {
                    visible: !settingsVm.googleConnected
                    text: !settingsVm.hasSyncQueue
                          ? "В демо-режиме синхронизация недоступна."
                          : settingsVm.hasClientSecret
                            ? "Войдите в браузере с тестовым аккаунтом. При обмене запланированные задачи появятся в Google, а события календаря — в Planner."
                            : settingsVm.clientSecretPath.length > 0
                              ? "Скачайте файл OAuth для настольного приложения в Google Cloud Console. Сохраните его по указанному пути и нажмите «Проверить файл»."
                              : settingsVm.connectionStatusText
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    Layout.fillWidth: true
                }

                ColumnLayout {
                    visible: !settingsVm.hasClientSecret && settingsVm.clientSecretPath.length > 0
                             && settingsVm.hasSyncQueue
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    TextEdit {
                        id: secretPath
                        objectName: "googleSetupPath"
                        text: settingsVm.clientSecretPath
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fontBody
                        font.weight: Font.DemiBold
                        Accessible.name: "Путь к файлу подключения Google"
                    }
                    Flow {
                        spacing: Theme.spacingSm
                        Layout.fillWidth: true
                        AppButton {
                            objectName: "checkGoogleFileButton"
                            text: "Проверить файл"
                            iconName: "refresh"
                            variant: "primary"
                            onClicked: {
                                settingsVm.refresh()
                                missingFile.visible = !settingsVm.hasClientSecret
                            }
                        }
                        AppButton {
                            objectName: "copyGooglePathButton"
                            text: copyReset.running ? "Скопировано" : "Скопировать путь"
                            onClicked: {
                                secretPath.selectAll()
                                secretPath.copy()
                                secretPath.deselect()
                                copyReset.restart()
                            }
                            Timer { id: copyReset; interval: 1600 }
                        }
                    }
                    Label {
                        id: missingFile
                        objectName: "googleFileCheckResult"
                        visible: false
                        text: "Файл не найден. Проверьте путь и имя client_secret.json."
                        color: Theme.danger
                        font.pixelSize: Theme.fontCaption + 1
                        font.family: Theme.fontFamily
                        wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                        Layout.fillWidth: true
                        Accessible.role: Accessible.AlertMessage
                    }
                }

                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }

                Switch {
                    objectName: "autoSyncSwitch"
                    text: "Синхронизировать автоматически"
                    checked: settingsVm.autoSyncEnabled
                    enabled: settingsVm.hasSyncQueue
                    onToggled: {
                        settingsVm.setAutoSyncEnabled(checked)
                        checked = Qt.binding(function() { return settingsVm.autoSyncEnabled })
                    }
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fontBody
                    Accessible.name: text
                    Layout.fillWidth: true
                }
                Label {
                    text: settingsVm.googleConnected ? settingsVm.syncStatusText
                          : settingsVm.autoSyncEnabled && settingsVm.hasSyncQueue
                            ? "Обмен начнётся после подключения Google. До этого задачи останутся на компьютере."
                            : settingsVm.syncStatusText
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                // Подключение и немедленное обновление по требованию.
                RowLayout {
                    visible: settingsVm.hasSyncQueue && (settingsVm.hasClientSecret || settingsVm.googleConnected)
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: Theme.spacingSm

                    AppButton {
                        objectName: "connectGoogleButton"
                        visible: !settingsVm.googleConnected
                        text: settingsVm.connectRunning
                              ? (page.compact ? "Ожидание входа…"
                                              : "Ожидание входа в браузере…")
                              : (page.compact ? "Подключить"
                                              : "Подключить Google Calendar")
                        variant: "primary"
                        iconName: "plus"
                        loading: settingsVm.connectRunning
                        enabled: settingsVm.connectEnabled
                        onClicked: settingsVm.connectGoogle()
                    }
                    AppButton {
                        objectName: "syncNowButton"
                        visible: settingsVm.googleConnected
                        text: settingsVm.syncRunning
                              ? "Синхронизация…" : "Синхронизировать сейчас"
                        variant: "primary"
                        iconName: "refresh"
                        loading: settingsVm.syncRunning
                        enabled: settingsVm.manualSyncEnabled
                        onClicked: settingsVm.syncNow()
                    }
                    BusyIndicator {
                        visible: settingsVm.syncBusy
                        running: settingsVm.syncBusy
                        implicitWidth: 24
                        implicitHeight: 24
                    }
                    Item { Layout.fillWidth: true }
                }

                // Сводка последнего синка + ошибка (без токенов).
                GridLayout {
                    visible: settingsVm.googleConnected
                             && (settingsVm.lastSyncSummary.length > 0
                                 || settingsVm.lastSyncAt !== "—")
                    columns: page.compact ? 1 : 2
                    columnSpacing: Theme.spacingLg
                    rowSpacing: Theme.spacingSm
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    Label {
                        text: "Последняя синхронизация:"
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        color: Theme.textSecondary
                    }
                    Label {
                        text: settingsVm.lastSyncAt
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        font.weight: Font.DemiBold
                        color: Theme.textPrimary
                    }

                    Label {
                        visible: settingsVm.lastSyncSummary.length > 0
                        text: "Итог:"
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        color: Theme.textSecondary
                    }
                    Label {
                        visible: settingsVm.lastSyncSummary.length > 0
                        text: settingsVm.lastSyncSummary
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        color: Theme.textPrimary
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                    }
                }

                Label {
                    objectName: "syncErrorLabel"
                    visible: settingsVm.lastSyncError.length > 0
                    text: settingsVm.lastSyncError
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    color: Theme.danger
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }

                Label {
                    visible: settingsVm.pendingOpsCount > 0 || settingsVm.terminalOpsCount > 0
                    text: "Ожидают отправки · " + settingsVm.pendingOpsCount
                          + "     Ошибки · " + settingsVm.terminalOpsCount
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                }
            }
        }

        // ---- Диагностика (локально, без токенов) ----
        Panel {
            objectName: "settingsDiagnosticsPanel"
            visible: page.section === SettingsLayout.Data
            Layout.fillWidth: true
            implicitHeight: diagColumn.implicitHeight + 2 * Theme.spacingLg

            ColumnLayout {
                id: diagColumn
                anchors.fill: parent
                anchors.margins: Theme.spacingLg
                spacing: Theme.spacingMd

                RowLayout {
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0
                    spacing: Theme.spacingSm
                    Rectangle {
                        implicitWidth: 36
                        implicitHeight: 36
                        radius: Theme.radiusSmall + 2
                        color: Theme.surfaceMuted
                        border.color: Theme.border
                        border.width: 1
                        AppIcon { anchors.centerIn: parent; name: "info"; color: Theme.textSecondary; size: 18 }
                    }
                    Label {
                        text: "Диагностика"
                        font.pixelSize: Theme.fontSubtitle
                        font.family: Theme.fontFamily
                        font.weight: Font.DemiBold
                        color: Theme.textPrimary
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Item { Layout.fillWidth: true }
                    AppButton {
                        id: copyButton
                        text: copyButton.copied ? "Скопировано" : "Копировать"
                        Accessible.name: "Копировать диагностику"
                        property bool copied: false
                        variant: "secondary"
                        iconName: "check"
                        onClicked: {
                            diagText.selectAll()
                            diagText.copy()
                            diagText.deselect()
                            copyButton.copied = true
                            copyResetTimer.restart()
                        }
                        Timer {
                            id: copyResetTimer
                            interval: 1600
                            onTriggered: copyButton.copied = false
                        }
                        ToolTip.visible: page.compact && hovered
                        ToolTip.text: copyButton.copied ? "Скопировано" : "Копировать"
                    }
                }

                GridLayout {
                    columns: page.columnWidth < 540 ? 1 : 2
                    columnSpacing: Theme.spacingLg
                    rowSpacing: Theme.spacingSm
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    component DiagKey: Label {
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        color: Theme.textSecondary
                    }
                    component DiagVal: Label {
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        font.weight: Font.DemiBold
                        color: Theme.textPrimary
                    }

                    DiagKey { text: "Последнее изменение на компьютере:" }
                    DiagVal { text: settingsVm.lastLocalChange }
                    DiagKey { text: "Метка синхронизации:" }
                    DiagVal {
                        text: settingsVm.syncCursor.startsWith("—") ? "Обмена ещё не было" : settingsVm.syncCursor
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        elide: Text.ElideMiddle
                        textFormat: Text.PlainText
                    }
                    DiagKey { text: "Версия схемы БД:" }
                    DiagVal { text: String(settingsVm.schemaVersion) }
                    DiagKey { text: "Задач (активных):" }
                    DiagVal { text: String(settingsVm.taskCount) }
                    DiagKey { text: "Регулярных задач:" }
                    DiagVal { text: String(settingsVm.dailyTaskCount) }
                    DiagKey { text: "Операций в очереди:" }
                    DiagVal { text: String(settingsVm.pendingOpsCount) }
                    DiagKey { text: "Создать / обновить / удалить:" }
                    DiagVal {
                        text: settingsVm.pendingCreateCount + " / " + settingsVm.pendingUpdateCount
                              + " / " + settingsVm.pendingDeleteCount
                    }
                    DiagKey { text: "Не удалось отправить:" }
                    DiagVal { text: String(settingsVm.terminalOpsCount) }
                    DiagKey { text: "Google-серий (активных):" }
                    DiagVal { text: String(settingsVm.externalActiveSeriesCount) }
                    DiagKey { text: "Google-серий (неподдерживаемых):" }
                    DiagVal { text: String(settingsVm.externalUnsupportedSeriesCount) }
                    DiagKey { text: "Google-серий (отменённых):" }
                    DiagVal { text: String(settingsVm.externalCancelledSeriesCount) }
                    DiagKey { text: "Ранее импортированных серий:" }
                    DiagVal { text: String(settingsVm.possibleLegacyMasterImportCount) }
                    DiagKey { text: "Обновление каталога серий:" }
                    DiagVal { text: settingsVm.externalSeriesLastRefresh }
                }

                // Скрытый носитель текста для «Копировать» (буфер обмена через
                // TextEdit.copy — без зависимости от Python-clipboard).
                TextEdit {
                    id: diagText
                    text: settingsVm.diagnosticsText
                    visible: false
                    readOnly: true
                }
            }
        }

        // ---- Справка о синхронизации и локальных полях ----
        Rectangle {
            visible: page.section === SettingsLayout.Sync
            Layout.fillWidth: true
            radius: Theme.radiusMedium
            implicitHeight: noteRow.implicitHeight + 2 * Theme.spacingMd
            color: Theme.accentSoft
            border.color: Theme.accentSoftBorder
            border.width: 1

            RowLayout {
                id: noteRow
                anchors.fill: parent
                anchors.margins: Theme.spacingMd
                spacing: Theme.spacingSm

                AppIcon {
                    name: "info"
                    size: 18
                    color: Theme.accent
                    Layout.alignment: Qt.AlignTop
                }
                Label {
                    text: settingsVm.autoSyncEnabled ? settingsVm.syncNote
                          : "Автоматический обмен выключен. После подключения нажмите «Синхронизировать сейчас», чтобы отправить и получить изменения. Задачи без даты и отметки о выполнении останутся в Planner."
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontCaption + 1
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    Layout.fillWidth: true
                }
            }
        }

        SettingRow {
            visible: page.section === SettingsLayout.Sync
            name: "Планирование с телефона"
            value: "После обмена задачи с датой появятся в Google Calendar на телефоне. Чтобы получать изменения в Planner автоматически, оставьте приложение открытым и включите автосинхронизацию."
            iconName: "calendar"
        }

        Item { implicitHeight: 1; Layout.fillWidth: true }
    }

    ConfirmDialog {
        id: tagDeleteDialog
        headerText: "Удалить тег?"
        message: "Тег будет убран у всех задач, но сами задачи останутся. Это локальное изменение не отправляется в Google Calendar."
        onConfirmed: uid => settingsVm.deleteTag(parseInt(uid))
    }

    ConfirmDialog {
        id: templateDeleteDialog
        headerText: "Удалить шаблон?"
        message: "Будет удалён только шаблон: задачи и серии, созданные из него, останутся без изменений."
        onConfirmed: uid => settingsVm.deleteTemplate(uid)
    }

    TemplateEditorDialog {
        id: templateEditor
        objectName: "settingsTemplateEditor"
        settingsVm: page.settingsModel
        onClosed: page.settingsModel.clearTemplateError()
        actionsVm: todayVm
    }
}
