import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

// Быстрое добавление задачи. Компактная строка по умолчанию: название +
// приоритет + «Детали». В компактном режиме название разбирается лёгким
// парсером (todayVm.addQuick): «Отчёт завтра 15:00» → дата/время сами.
// Раскрытые «Детали» дают явные поля с нативными пикерами даты/времени
// (todayVm.addTaskDetailed) — сырые строки дат пользователь не видит.
// Enter создаёт задачу, Escape сворачивает детали, сохраняя черновик. Вся валидация — в
// Python: невалидный ввод даёт видимую ошибку и не «вешает» интерфейс.
Panel {
    id: quickAdd

    property bool expanded: false
    readonly property bool popupOpen: tags.pickerOpen || priorityMenu.visible || dateField.pickerOpen || timeField.pickerOpen
    readonly property var preview: todayVm.todayIso && !expanded && !hasDetails
                                   ? todayVm.previewQuick(titleField.text) : ({})
    readonly property string whenText: {
        var date = calendarCheck.checked ? dateField.dateText : preview.date
        if (!date) return "Без даты"
        var time = calendarCheck.checked ? (allDayCheck.checked ? "" : timeField.timeText) : preview.time
        var day = date === todayVm.todayIso ? "Сегодня" :
                  (typeof uiVm !== "undefined" ? uiVm.humanDate(date) : date)
        return day + " · " + (time || (calendarCheck.checked && !allDayCheck.checked
                                      ? "Укажите время" : "Весь день"))
    }

    function toggleDetails() {
        if (!expanded && preview.date) {
            var parsed = preview
            titleField.text = parsed.title
            calendarCheck.checked = true
            dateField.dateText = parsed.date
            allDayCheck.checked = parsed.allDay
            timeField.timeText = parsed.time
        }
        expanded = !expanded
    }

    property int priority: 0
    readonly property bool hasDetails: notesField.text.length > 0 || calendarCheck.checked
    // Компактная раскладка окна: кнопки без подписей, чтобы строка не ломалась.
    property bool compact: false
    property var draftStore: typeof draftsVm !== "undefined" ? draftsVm : null
    property var preferences: typeof prefsVm !== "undefined" ? prefsVm : null
    property bool draftRestored: false
    property bool _draftReady: false
    property bool _draftHydrating: false
    property bool _draftTouched: false
    property bool _durationCustomized: false

    Connections {
        target: quickAdd.preferences
        function onSettingsChanged() {
            if (quickAdd._durationCustomized || quickAdd.draftRestored) return
            quickAdd._draftHydrating = true
            durationPicker.reset(String(quickAdd.preferences.defaultDurationMinutes))
            quickAdd._draftHydrating = false
            if (quickAdd._draftTouched) quickAdd.persistDraft()
        }
    }

    onPriorityChanged: persistDraft()
    onExpandedChanged: persistDraft()
    Component.onCompleted: restoreDraft()
    Component.onDestruction: {
        if (_draftTouched || draftRestored) persistDraft()
        if (draftStore) draftStore.flush()
    }

    implicitHeight: layout.implicitHeight + 2 * Theme.spacingMd
    borderColor: titleField.activeFocus ? Theme.accent : Theme.borderStrong

    function focusInput() {
        titleField.forceActiveFocus()
        titleField.selectAll()
    }

    function clearForm() {
        todayVm.clearError()
        _draftHydrating = true
        titleField.text = ""
        notesField.text = ""
        tags.reset([])
        dateField.dateText = ""
        timeField.timeText = ""
        durationPicker.reset(preferences ? String(preferences.defaultDurationMinutes) : "")
        calendarCheck.checked = false
        allDayCheck.checked = false
        quickAdd.priority = 0
        expanded = false
        _draftHydrating = false
        _draftTouched = false
        _durationCustomized = false
        draftRestored = false
        if (draftStore) draftStore.discardDraft("quick-add", "")
    }

    function persistDraft() {
        if (!_draftReady || _draftHydrating || !draftStore) return
        if (!_draftTouched && !draftRestored && titleField.text.length === 0
                && notesField.text.length === 0 && priority === 0
                && !calendarCheck.checked && !tags.selectedIds.length) return
        _draftTouched = true
        draftStore.saveDraft("quick-add", "", {
            title: titleField.text, notes: notesField.text,
            priority: priority, expanded: expanded, tagIds: tags.selectedIds,
            calendarChecked: calendarCheck.checked, allDay: allDayCheck.checked,
            dateText: dateField.dateText, timeText: timeField.timeText,
            durationText: durationPicker.durationText
        })
    }

    function restoreDraft() {
        _draftHydrating = true
        durationPicker.reset(preferences ? String(preferences.defaultDurationMinutes) : "")
        var data = draftStore ? draftStore.loadDraft("quick-add", "") : ({})
        if (data && Object.keys(data).length > 0) {
            titleField.text = data.title || ""
            notesField.text = data.notes || ""
            priority = data.priority || 0
            tags.reset(data.tagIds || [])
            expanded = !!data.expanded
            calendarCheck.checked = !!data.calendarChecked
            allDayCheck.checked = !!data.allDay
            dateField.dateText = data.dateText || ""
            timeField.timeText = data.timeText || ""
            durationPicker.reset(data.durationText || "")
            draftRestored = true
        }
        _draftHydrating = false
        _draftReady = true
    }

    function submit() {
        if (todayVm.busy)
            return
        if (!tags.finishInput()) {
            expanded = true
            return
        }
        var ok
        // Collapsing the controls only hides them; it must not discard notes
        // or an explicitly selected schedule when the task is submitted.
        if (quickAdd.expanded || quickAdd.hasDetails) {
            ok = todayVm.addTaskDetailed(
                titleField.text, notesField.text, quickAdd.priority,
                calendarCheck.checked, allDayCheck.checked,
                dateField.dateText, timeField.timeText,
                allDayCheck.checked ? "" : durationPicker.durationText, tags.selectedIds)
        } else {
            ok = todayVm.addQuick(titleField.text, quickAdd.priority, tags.selectedIds)
        }
        if (ok) {
            clearForm()
            titleField.forceActiveFocus()
        } else if (calendarCheck.checked && !allDayCheck.checked && !timeField.validTime) {
            // Keep the draft, including the incomplete minutes, ready to fix.
            quickAdd.expanded = true
            timeField.focusInput()
        }
    }

    // Меню выбора приоритета — держит компактную строку лёгкой.
    AppMenu {
        id: priorityMenu
        MenuItem { text: "Без приоритета"; onTriggered: quickAdd.priority = 0 }
        MenuItem { text: "Низкий";        onTriggered: quickAdd.priority = 1 }
        MenuItem { text: "Средний";       onTriggered: quickAdd.priority = 2 }
        MenuItem { text: "Высокий";       onTriggered: quickAdd.priority = 3 }
    }

    ColumnLayout {
        id: layout
        anchors.fill: parent
        anchors.margins: Theme.spacingMd
        spacing: Theme.spacingMd

        // ---- компактная строка ----
        RowLayout {
            spacing: Theme.spacingSm
            Layout.fillWidth: true

            AppTextField {
                id: titleField
                objectName: "quickAddTitle"
                Accessible.name: "Быстрое добавление задачи"
                placeholderText: width > 296 ? "Например, «Отчёт завтра в 15:00»" : "Новая задача…"
                background: Item {}
                leftPadding: 4
                rightPadding: 0
                font.pixelSize: Theme.fontSubtitle
                Layout.minimumWidth: 90
                Layout.fillWidth: true
                onAccepted: quickAdd.submit()
                Keys.onEscapePressed: {
                    if (quickAdd.expanded) quickAdd.expanded = false
                    else quickAdd.forceActiveFocus()
                }
                onTextChanged: {
                    todayVm.clearError()
                    quickAdd.persistDraft()
                }
            }
            IconButton {
                objectName: "quickAddPriority"
                iconName: "flag"
                glyphColor: quickAdd.priority ? Theme.priorityColor(quickAdd.priority) : Theme.textMuted
                tip: "Приоритет · " + Theme.priorityName(quickAdd.priority)
                onClicked: priorityMenu.popup(this, width - priorityMenu.width, height + 4)
            }
            AppButton {
                objectName: "quickAddDetails"
                text: quickAdd.expanded ? "Свернуть" : "Детали"
                variant: "ghost"
                iconName: quickAdd.expanded ? "chevron-up" : "chevron-down"
                leftPadding: 6
                onClicked: quickAdd.toggleDetails()
            }
            AppButton {
                objectName: "quickAddSubmit"
                text: "Добавить"
                variant: "primary"
                iconName: "plus"
                enabled: !todayVm.busy && titleField.text.trim().length > 0
                onClicked: quickAdd.submit()
                ToolTip.visible: hovered
                ToolTip.text: "Добавить (Enter)"
            }
        }

        RowLayout {
            visible: quickAdd.draftRestored || quickAdd._draftTouched || titleField.text.length > 0
            Layout.fillWidth: true
            spacing: Theme.spacingSm
            AppIcon {
                name: calendarCheck.checked || quickAdd.preview.date ? "calendar" : "inbox"
                color: Theme.accent
                size: 16
            }
            Label {
                objectName: "quickAddPreview"
                text: quickAdd.whenText
                color: Theme.accent
                font.weight: Font.Medium
                font.pixelSize: Theme.fontCaption
                elide: Text.ElideRight
                Layout.fillWidth: true
            }
            Badge {
                visible: !quickAdd.expanded && tags.selectedIds.length > 0
                text: tags.selectedIds.length + " " + Theme.plural(tags.selectedIds.length, "тег", "тега", "тегов")
            }
            PriorityPill { priority: quickAdd.priority }
            Label {
                objectName: "quickAddDraftNotice"
                text: quickAdd.draftRestored ? "Черновик восстановлен" : "Черновик"
                visible: !!quickAdd.draftStore && (quickAdd.draftRestored || quickAdd._draftTouched)
                color: Theme.textMuted
                font.pixelSize: Theme.fontCaption
            }
            IconButton {
                objectName: "quickAddDiscardDraft"
                tip: "Сбросить черновик"
                iconName: "close"
                onClicked: quickAdd.clearForm()
            }
        }
        Label {
            text: quickAdd.draftStore ? quickAdd.draftStore.storageError : ""
            visible: text.length > 0
            color: Theme.warningText
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        // ---- расширенные поля ----
        ColumnLayout {
            id: details
            visible: quickAdd.expanded
            spacing: Theme.spacingMd
            Layout.fillWidth: true
            opacity: visible ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 120 } }

            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.border }

            AppTextField {
                id: notesField
                objectName: "quickAddNotes"
                placeholderText: "Заметка (необязательно)"
                Layout.fillWidth: true
                onTextChanged: quickAdd.persistDraft()
            }

            TagPicker {
                id: tags
                objectName: "quickAddTags"
                Layout.fillWidth: true
                availableTags: todayVm.availableTags
                onCreateRequested: name => handleCreated(todayVm.createTag(name))
                onSelectedIdsChanged: quickAdd.persistDraft()
            }

            RowLayout {
                spacing: Theme.spacingMd
                Layout.fillWidth: true

                CheckBox {
                    id: calendarCheck
                    objectName: "quickAddCalendar"
                    text: "Назначить дату"
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                    onCheckedChanged: {
                        // дата по умолчанию — сегодня (правило в Python)
                        if (checked && dateField.dateText === "") {
                            var res = todayVm.applyEditorPreset("today", "allday", "", "")
                            if (res.ok) dateField.dateText = res.dateText
                        }
                        quickAdd.persistDraft()
                    }
                }
                CheckBox {
                    id: allDayCheck
                    objectName: "quickAddAllDay"
                    onCheckedChanged: quickAdd.persistDraft()
                    text: "Весь день"
                    visible: calendarCheck.checked
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                }
                Item { Layout.fillWidth: true }
            }

            Flow {
                spacing: Theme.spacingSm
                visible: calendarCheck.checked
                Layout.fillWidth: true

                DatePickerField {
                    id: dateField
                    objectName: "quickAddDate"
                    width: 230
                    onDateTextChanged: quickAdd.persistDraft()
                }
                TimePickerField {
                    id: timeField
                    objectName: "quickAddTime"
                    visible: !allDayCheck.checked
                    onAccepted: quickAdd.submit()
                    onTimeTextChanged: quickAdd.persistDraft()
                }
            }

            DurationPicker {
                id: durationPicker
                objectName: "quickAddDuration"
                visible: calendarCheck.checked && !allDayCheck.checked
                presets: todayVm.durationPresets
                Layout.fillWidth: true
                onDurationTextChanged: {
                    if (quickAdd._draftReady && !quickAdd._draftHydrating)
                        quickAdd._durationCustomized = true
                    quickAdd.persistDraft()
                }
            }
        }

        Label {
            text: todayVm.errorMessage
            visible: todayVm.errorMessage.length > 0
            color: Theme.danger
            font.pixelSize: Theme.fontCaption
            font.family: Theme.fontFamily
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }
    }
}
