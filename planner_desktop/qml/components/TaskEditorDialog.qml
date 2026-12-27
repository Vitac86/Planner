import QtQuick
import QtQuick.Controls
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import QtQuick.Effects

import "../theme"

// Единый диалог создания/редактирования задачи.
//
// vm — Today/Calendar/History ViewModel: общий контракт TaskActionsViewModel
// (saveEditor/editorDataFor/applyEditorPreset/editorError/busy).
//
// Планирование — сегментами «Без даты» / «Весь день» / «Со временем»
// с нативными контролами (DatePickerField/TimePickerField/DurationPicker)
// и пресетами (SchedulePresetBar, семантика в domain/scheduling.py).
// Сырые строки дат пользователь не видит; финальная валидация — Python:
// при ошибке диалог остаётся открытым и редактируемым.
//
// Клавиатура: Enter в полях названия/времени сохраняет, Ctrl+S сохраняет,
// Esc закрывает. Кнопки выключаются на время операции (vm.busy).
Dialog {
    id: taskEditorDialog

    property var vm
    property bool isEdit: false
    property string taskUid: ""
    property bool recurringInstance: false
    property bool linkedTask: false
    // Optional injections keep this component usable in isolated QML tests.
    property var draftStore: typeof draftsVm !== "undefined" ? draftsVm : null
    property var preferences: typeof prefsVm !== "undefined" ? prefsVm : null
    property bool draftRestored: false
    property bool _draftActive: false
    property bool _draftHydrating: false
    property bool _draftTouched: false
    property string _draftContext: "editor:new"
    property string _draftUid: ""
    property var _draftBaseData: ({})
    property var _draftBaseline: ({})
    property var draftConflicts: []

    // Экземпляр ЛОКАЛЬНОЙ серии (Phase 3.2A): сохранение всегда идёт через
    // явный выбор области изменений (SeriesScopeDialog).
    property bool seriesOccurrence: false
    property bool seriesException: false
    property string seriesUid: ""
    property string seriesSummaryText: ""
    property string seriesTimezone: ""
    property bool seriesLinkedToGoogle: false
    property string seriesLinkStatus: "Локальная серия"
    // Повторение для НОВОЙ задачи: включается тумблером, сохраняется
    // как локальная серия (vm.saveEditorAsSeries).
    property string occurrenceSyncStatus: ""
    property string occurrenceSyncStatusText: ""
    property string occurrenceOriginalSlot: ""
    property string occurrenceRemoteStatus: ""
    // Phase 3.2B3C1: удалённое разделение «этот и будущие» связанной серии.
    property bool remoteSplitEligible: false
    property bool remoteSplitPending: false
    property string remoteSplitStatusText: ""
    property string remoteSplitRole: ""
    property bool recurEnabled: false
    // Снимки исходного состояния для детекции изменений расписания/правила.
    property string _origScheduleJson: ""
    property string _origRuleJson: ""
    property var _scopeDialogObject: null
    property var _deleteSeriesConfirmObject: null
    property var _templatePickerObject: null
    property var _seriesGoogleLinkObject: null
    property var _occurrenceCancelObject: null
    property var _remoteSplitDialogObject: null

    // Режим планирования: "none" | "allday" | "timed" (domain/scheduling.py).
    property string schedMode: "none"
    property string inputError: ""

    readonly property bool compact: (parent ? parent.height : 720) < 640
    readonly property bool hasDraft: draftRestored || _draftTouched
    readonly property bool slotDiffers: draftRestored && !isEdit && !!_draftBaseData.slotRequested
        && (schedMode !== _draftBaseData.mode || dateField.dateText !== _draftBaseData.dateText
            || (schedMode === "timed" && timeField.timeText !== _draftBaseData.timeText))

    function applyRequestedSlot() {
        if (!slotDiffers) return
        schedMode = _draftBaseData.mode
        dateField.dateText = _draftBaseData.dateText
        timeField.timeText = _draftBaseData.timeText || ""
        if (schedMode === "timed" && !durationPicker.durationText)
            durationPicker.reset(_defaultDuration())
        _updateRecurrenceSummary()
    }

    // Только предпросмотр. Итоговый интервал проверяет и сохраняет Python.
    function endTimePreview(start, duration) {
        var match = /^([01]?\d|2[0-3]):([0-5]\d)$/.exec(start)
        var minutes = Number(duration || 60)
        if (!match || !Number.isInteger(minutes) || minutes < 1 || minutes > 1440)
            return ""
        var end = Number(match[1]) * 60 + Number(match[2]) + minutes
        return "до " + String(Math.floor(end / 60) % 24).padStart(2, "0")
               + ":" + String(end % 60).padStart(2, "0")
               + (end >= 1440 ? " (+1 день)" : "")
    }

    signal deleteRequested(string uid)

    onSchedModeChanged: _draftChanged()
    onRecurEnabledChanged: _draftChanged()
    onAboutToHide: {
        if (compareDraft.visible) compareDraft.close()
        _persistDraft()
        if (draftStore) draftStore.flush()
        _draftActive = false
    }

    parent: Overlay.overlay
    anchors.centerIn: parent
    modal: true
    focus: true
    width: Math.min(640, (parent ? parent.width : 680) - 32)
    height: Math.min(implicitHeight,
                     Math.max(360, (parent ? parent.height : 720) - 32))
    horizontalPadding: Theme.spacingXl
    verticalPadding: Theme.spacingLg
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    enter: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 0.0; to: 1.0; duration: 150 }
            NumberAnimation { property: "scale"; from: 0.96; to: 1.0; duration: 180; easing.type: Easing.OutCubic }
        }
    }
    exit: Transition {
        ParallelAnimation {
            NumberAnimation { property: "opacity"; from: 1.0; to: 0.0; duration: 120 }
            NumberAnimation { property: "scale"; from: 1.0; to: 0.98; duration: 120; easing.type: Easing.InCubic }
        }
    }

    Overlay.modal: Rectangle {
        color: Qt.rgba(0.09, 0.10, 0.16, 0.42)
        Behavior on opacity { NumberAnimation { duration: 140 } }
    }

    background: Rectangle {
        radius: Theme.radiusLarge
        color: Theme.surface
        border.color: Theme.border
        border.width: 1
        layer.enabled: GraphicsInfo.api !== GraphicsInfo.Software
        layer.effect: MultiEffect {
            shadowEnabled: true
            shadowColor: Theme.shadowColor
            blurMax: Theme.shadowBlurMax
            shadowBlur: Theme.elevDialogBlur
            shadowVerticalOffset: Theme.elevDialogY
            shadowOpacity: Theme.elevDialogOpacity
            autoPaddingEnabled: true
        }
    }

    // Ctrl+S сохраняет, пока диалог открыт (и не мешает окну, когда закрыт).
    Shortcut {
        sequence: "Ctrl+S"
        enabled: taskEditorDialog.opened && taskEditorDialog.activeFocus && !compareDraft.visible
                 && !timeField.pickerOpen && !dateField.pickerOpen && !tagPicker.pickerOpen
        onActivated: taskEditorDialog.submit()
    }

    // ---- открытие ----------------------------------------------------------

    function _defaultDuration() {
        return preferences ? String(preferences.defaultDurationMinutes) : "60"
    }

    function _draftPayload() {
        return {
            title: titleField.text, notes: notesArea.text,
            priority: priorityRow.current, mode: schedMode,
            dateText: dateField.dateText, timeText: timeField.timeText,
            durationText: durationPicker.durationText,
            completed: completedCheck.checked, tagIds: tagPicker.selectedIds,
            recurring: recurEnabled, rule: ruleEditor.ruleMap(),
            rulePreset: ruleEditor.currentPreset,
            ruleCustomVisible: ruleEditor.customVisible
        }
    }

    function _draftChanged() {
        if (!_draftActive || _draftHydrating) return
        inputError = ""
        if (vm && vm.editorError) vm.clearEditorError()
        _draftTouched = true
        _persistDraft()
    }

    function _persistDraft() {
        if (!draftStore || !_draftActive || _draftHydrating || !(_draftTouched || draftRestored))
            return
        var fields = _draftPayload()
        var patch = _draftUid ? draftStore.editorPatch(_draftBaseline, fields) : fields
        draftStore.saveDraft(_draftContext, _draftUid, patch)
        if (_draftUid && Object.keys(patch).length === 0) {
            draftConflicts = []
            _draftTouched = false
            draftRestored = false
        }
    }

    // Compare the same values the controls display (including duration defaults).
    // A changed database field not touched by this form always wins.
    function _loadEditor(data, patch) {
        _draftHydrating = true
        _draftBaseData = data
        _resetForm(data)
        _draftBaseline = _draftPayload()
        draftConflicts = []
        if (patch && Object.keys(patch).length > 0) {
            if (_draftUid && draftStore) {
                var merged = draftStore.mergeEditorPatch(patch, _draftBaseline)
                _draftBaseline = merged.base
                draftConflicts = merged.conflicts
                patch = merged.fields
            }
            _restoreFields(patch)
        }
        _draftHydrating = false
        return patch && Object.keys(patch).length > 0
    }

    function _checkCurrentEdit(scopeChosen) {
        if (!isEdit || !draftStore) return true
        var latest = vm.editorDataFor(taskUid)
        if (!latest || !latest.exists) {
            inputError = "Задача удалена. Скопируйте нужный текст перед закрытием."
            return false
        }
        if (!!latest.isSeriesOccurrence !== seriesOccurrence
                || !!latest.isRecurringInstance !== recurringInstance
                || (latest.seriesUid || "") !== seriesUid) {
            inputError = "Изменилась связь с серией. Скопируйте правки и откройте задачу заново."
            return false
        }
        if (JSON.stringify(latest) !== JSON.stringify(_draftBaseData)) {
            var patch = draftStore.editorPatch(_draftBaseline, _draftPayload())
            _loadEditor(latest, patch)
            _persistDraft()
            if (scopeChosen && !draftConflicts.length) {
                inputError = "Серия изменилась. Проверьте данные и выберите область изменений заново."
                return false
            }
        }
        if (!draftConflicts.length) return true
        compareDraft.open()
        return false
    }

    function resolveDraftField(useMine) {
        if (!draftConflicts.length) return
        var latest = draftConflicts[0].latest
        _draftHydrating = true
        if (!useMine) _restoreFields(latest)
        _draftBaseline = Object.assign({}, _draftBaseline, latest)
        draftConflicts = draftConflicts.slice(1)
        _draftHydrating = false
        _draftChanged()
        if (!draftConflicts.length) compareDraft.close()
    }

    function _restoreFields(data) {
        // Only editable fields are restored. Link/series metadata and the
        // original schedule for scope decisions always come from the task DB.
        if (data.title !== undefined) titleField.text = data.title
        if (data.notes !== undefined) notesArea.text = data.notes
        if (data.priority !== undefined) _setPriority(data.priority)
        if (data.mode !== undefined && !recurringInstance) schedMode = data.mode
        if (!recurringInstance) {
            if (data.dateText !== undefined) dateField.dateText = data.dateText
            if (data.timeText !== undefined) timeField.timeText = data.timeText
            if (data.durationText !== undefined) durationPicker.reset(data.durationText)
        }
        if (data.completed !== undefined) completedCheck.checked = data.completed
        if (data.tagIds !== undefined) tagPicker.reset(data.tagIds)
        if (!isEdit && data.recurring !== undefined) recurEnabled = data.recurring
        if (data.rule !== undefined && (!isEdit || seriesOccurrence)) {
            ruleEditor.reset(data.rule, data.rulePreset || "")
            ruleEditor.customVisible = !!data.ruleCustomVisible
        }
        _updateRecurrenceSummary()
    }

    function _beginDraft(data, context, uid, restore) {
        _persistDraft()
        _draftActive = false
        _draftTouched = false
        draftRestored = false
        _draftContext = context
        _draftUid = uid
        var saved = draftStore && restore ? draftStore.loadDraft(context, uid) : ({})
        draftRestored = _loadEditor(data, saved)
        if (!draftRestored && saved && Object.keys(saved).length)
            draftStore.discardDraft(context, uid)
        _draftActive = true
    }

    function discardDraft() {
        if (draftStore) draftStore.discardDraft(_draftContext, _draftUid)
        _draftHydrating = true
        var original = isEdit ? vm.editorDataFor(taskUid) : _draftBaseData
        if (isEdit && (!original || !original.exists)) {
            _draftActive = false
            close()
        } else {
            _loadEditor(original, {})
        }
        draftRestored = false
        _draftTouched = false
        _draftHydrating = false
    }

    function _savedSuccessfully() {
        _draftActive = false
        _draftTouched = false
        draftRestored = false
        if (draftStore) draftStore.discardDraft(_draftContext, _draftUid)
        close()
    }

    function _prepareNestedPopups() {
        if (!taskEditorDialog._scopeDialogObject)
            taskEditorDialog._scopeDialogObject =
                scopeDialogFactory.createObject(taskEditorDialog.parent)
        if (!taskEditorDialog._deleteSeriesConfirmObject)
            taskEditorDialog._deleteSeriesConfirmObject =
                deleteSeriesConfirmFactory.createObject(taskEditorDialog.parent)
        if (!taskEditorDialog._templatePickerObject)
            taskEditorDialog._templatePickerObject =
                templatePickerFactory.createObject(taskEditorDialog.parent)
        if (!taskEditorDialog._seriesGoogleLinkObject)
            taskEditorDialog._seriesGoogleLinkObject =
                seriesGoogleLinkFactory.createObject(taskEditorDialog.parent)
        if (!taskEditorDialog._occurrenceCancelObject)
            taskEditorDialog._occurrenceCancelObject =
                occurrenceCancelFactory.createObject(taskEditorDialog.parent)
        if (!taskEditorDialog._remoteSplitDialogObject)
            taskEditorDialog._remoteSplitDialogObject =
                remoteSplitDialogFactory.createObject(taskEditorDialog.parent)
    }

    function _resetForm(data) {
        taskEditorDialog._prepareNestedPopups()
        titleField.text = data.title || ""
        notesArea.text = data.notes || ""
        taskEditorDialog._setPriority(data.priority || 0)
        taskEditorDialog.schedMode = data.mode || "none"
        dateField.dateText = data.dateText || ""
        timeField.timeText = data.timeText || ""
        durationPicker.reset(data.durationText || _defaultDuration())
        completedCheck.checked = !!data.completed
        tagPicker.reset(data.tagIds || [])
        taskEditorDialog.linkedTask = !!data.isLinked
        taskEditorDialog.seriesOccurrence = !!data.isSeriesOccurrence
        taskEditorDialog.seriesException = !!data.isSeriesException
        taskEditorDialog.seriesUid = data.seriesUid || ""
        taskEditorDialog.seriesSummaryText = data.seriesSummary || ""
        taskEditorDialog.seriesTimezone = data.timezoneName || ""
        taskEditorDialog.seriesLinkedToGoogle = !!data.seriesLinkedToGoogle
        taskEditorDialog.seriesLinkStatus = data.seriesLinkStatus || "Локальная серия"
        taskEditorDialog.occurrenceSyncStatus = data.occurrenceSyncStatus || ""
        taskEditorDialog.occurrenceSyncStatusText = data.occurrenceSyncStatusText || ""
        taskEditorDialog.occurrenceOriginalSlot = data.occurrenceOriginalSlot || data.occurrenceKey || ""
        taskEditorDialog.occurrenceRemoteStatus = data.occurrenceRemoteStatus || ""
        taskEditorDialog.remoteSplitEligible = !!data.remoteSplitEligible
        taskEditorDialog.remoteSplitPending = !!data.remoteSplitPending
        taskEditorDialog.remoteSplitStatusText = data.remoteSplitStatusText || ""
        taskEditorDialog.remoteSplitRole = data.remoteSplitRole || ""
        taskEditorDialog.recurEnabled = !!data.recurring || taskEditorDialog.seriesOccurrence
        ruleEditor.reset(data.rule || {},
                         (data.recurring || data.isSeriesOccurrence) ? "custom" : "every_day")
        taskEditorDialog._origScheduleJson = taskEditorDialog._scheduleJson()
        taskEditorDialog._origRuleJson = JSON.stringify(ruleEditor.ruleMap())
        taskEditorDialog._updateRecurrenceSummary()
        inputError = ""
        vm.clearEditorError()
        Qt.callLater(function() {
            if (formScroll.contentItem)
                formScroll.contentItem.contentY = 0
        })
    }

    function openForCreate(prefillDateText, explicitUndated) {
        isEdit = false
        taskUid = ""
        recurringInstance = false
        _beginDraft({
            mode: (prefillDateText && prefillDateText.length > 0) ? "allday" : "none",
            slotRequested: !!prefillDateText || !!explicitUndated,
            dateText: prefillDateText || "", durationText: _defaultDuration()
        }, "editor:new", "", true)
        open()
        titleField.forceActiveFocus()
    }

    function openTemplatePicker() {
        taskEditorDialog._prepareNestedPopups()
        taskEditorDialog._templatePickerObject.templates =
            taskEditorDialog.vm ? taskEditorDialog.vm.taskTemplates : []
        taskEditorDialog._templatePickerObject.open()
    }

    // Создание из шаблона: форма предзаполнена, ничего не сохранено
    // до явного «Создать». data — vm.templatePrefill(uid).
    function openFromTemplate(data) {
        if (!data || !data.exists) return
        var saved = draftStore ? draftStore.loadDraft("editor:new", "") : ({})
        if (saved && Object.keys(saved).length > 0) {
            replaceDraft.pending = data
            replaceDraft.openFor("")
            return
        }
        _openTemplate(data)
    }

    function _openTemplate(data) {
        isEdit = false
        taskUid = ""
        recurringInstance = false
        _beginDraft(data, "editor:new", "", false)
        _draftChanged()
        open()
        titleField.forceActiveFocus()
    }

    // Ctrl+Shift+N: сразу запланированная задача (ближайший час; дата —
    // сегодня или переданная, например выбранный день календаря).
    function openForCreateScheduled(prefillDateText, prefillTimeText) {
        isEdit = false
        taskUid = ""
        recurringInstance = false
        var defaults = vm.newScheduledDefaults()
        // Without an explicit slot the next hour may be tomorrow at 00:00.
        // Other selected days and explicit grid times remain authoritative.
        var followClock = !prefillTimeText && prefillDateText === defaults.todayText
        _beginDraft({
            mode: defaults.mode,
            dateText: prefillDateText && !followClock ? prefillDateText : defaults.dateText,
            slotRequested: !!prefillDateText || !!prefillTimeText,
            timeText: prefillTimeText || defaults.timeText, durationText: _defaultDuration()
        }, "editor:new", "", true)
        open()
        titleField.forceActiveFocus()
    }

    function openForTags(uid) {
        openForEdit(uid)
        Qt.callLater(function() {
            if (!taskEditorDialog.visible || taskUid !== uid) return
            tagPicker.focusTags()
            formScroll.contentItem.contentY = Math.max(0,
                formScroll.contentHeight - formScroll.availableHeight)
        })
    }

    function openForEdit(uid) {
        var data = vm.editorDataFor(uid)
        if (!data || !data.exists) {
            if (draftStore) {
                draftStore.discardDraft("editor:task", uid)
                draftStore.discardDraft("editor:occurrence", uid)
            }
            return
        }
        isEdit = true
        taskUid = uid
        recurringInstance = data.isRecurringInstance
        _beginDraft(data, data.isSeriesOccurrence ? "editor:occurrence" : "editor:task",
                    uid, true)
        open()
        titleField.forceActiveFocus()
    }

    // ---- повторение (локальные серии, Phase 3.2A) ------------------------

    function _scheduleJson() {
        return JSON.stringify([
            taskEditorDialog.schedMode, dateField.dateText, timeField.timeText,
            durationPicker.durationText
        ])
    }

    function _recurrencePayload() {
        return {
            title: titleField.text,
            notes: notesArea.text,
            priority: priorityRow.current,
            scheduled: taskEditorDialog.schedMode !== "none",
            isAllDay: taskEditorDialog.schedMode === "allday",
            dateText: taskEditorDialog.schedMode !== "none" ? dateField.dateText : "",
            timeText: taskEditorDialog.schedMode === "timed" ? timeField.timeText : "",
            durationText: taskEditorDialog.schedMode === "timed" ? durationPicker.durationText : "",
            completed: completedCheck.checked,
            tagIds: tagPicker.selectedIds,
            rule: ruleEditor.ruleMap()
        }
    }

    function _updateRecurrenceSummary() {
        if (!taskEditorDialog.recurEnabled || taskEditorDialog.recurringInstance || !taskEditorDialog.vm) {
            ruleEditor.summaryText = ""
            ruleEditor.errorText = ""
            return
        }
        if (taskEditorDialog.schedMode === "none") {
            ruleEditor.summaryText = ""
            ruleEditor.errorText = "Для повторения укажите дату начала."
            return
        }
        var res = taskEditorDialog.vm.recurrenceSummary(taskEditorDialog._recurrencePayload())
        ruleEditor.summaryText = res.ok ? res.summary : ""
        ruleEditor.errorText = res.ok ? "" : res.error
    }

    function _saveScoped(scope) {
        if (!_checkCurrentEdit(true)) return
        // Phase 3.2B3C1: «Этот и будущие» для связанной серии — удалённое
        // разделение на два мастера через отдельный диалог подтверждения.
        if (scope === "this_and_future" && taskEditorDialog.seriesLinkedToGoogle) {
            taskEditorDialog._prepareNestedPopups()
            taskEditorDialog._remoteSplitDialogObject.openFor(
                taskEditorDialog.taskUid, taskEditorDialog._recurrencePayload())
            return
        }
        var ok = taskEditorDialog.vm.saveOccurrenceScoped(
            taskEditorDialog.taskUid, scope, taskEditorDialog._recurrencePayload())
        if (ok)
            taskEditorDialog._savedSuccessfully()
    }

    // ---- режимы и пресеты -----------------------------------------------------

    function _setMode(value) {
        if (taskEditorDialog.recurringInstance || (recurEnabled && value === "none"))
            return
        if (value === taskEditorDialog.schedMode)
            return
        taskEditorDialog.schedMode = value
        if (value === "timed" && !durationPicker.durationText)
            durationPicker.reset(_defaultDuration())
        // Дозаполнение по умолчанию — из Python (DEFAULT_START_TIME и т.п.).
        if (value !== "none"
                && (dateField.dateText === ""
                    || (value === "timed" && timeField.timeText === ""))) {
            var res = vm.applyEditorPreset(
                "today", value, dateField.dateText, timeField.timeText)
            if (res.ok) {
                if (dateField.dateText === "")
                    dateField.dateText = res.dateText
                if (value === "timed" && timeField.timeText === "")
                    timeField.timeText = res.timeText
            }
        }
        taskEditorDialog._updateRecurrenceSummary()
    }

    function _applyPreset(presetId) {
        if (taskEditorDialog.recurringInstance)
            return
        var res = vm.applyEditorPreset(
            presetId, taskEditorDialog.schedMode, dateField.dateText, timeField.timeText)
        if (!res.ok)
            return
        taskEditorDialog.schedMode = res.mode
        if (res.mode === "timed" && !durationPicker.durationText)
            durationPicker.reset(_defaultDuration())
        dateField.dateText = res.dateText
        timeField.timeText = res.timeText
        taskEditorDialog._updateRecurrenceSummary()
    }

    function _setPriority(p) {
        priorityRow.current = Math.max(0, Math.min(3, p))
    }

    function submit() {
        if (vm.busy || !_draftActive || compareDraft.visible || !tagPicker.finishInput() || !_checkCurrentEdit(false))
            return
        // Вернуть первое некорректное поле в видимую часть формы.
        // Незавершённые поля обрабатываем до вызова сервиса.
        if (!titleField.text.trim()) {
            titleField.forceActiveFocus()
            formScroll.contentItem.contentY = 0
        } else if (schedMode === "timed" && !timeField.validTime) {
            // strptime принимает и «9:3». Не сохранять недописанные минуты как 03.
            inputError = "Укажите время начала, например 09:30."
            timeField.focusInput()
            return
        } else if (schedMode === "timed" && durationPicker.customVisible
                   && !durationPicker.validCustom) {
            inputError = "Укажите длительность от 1 до 1440 минут."
            durationPicker.focusCustom()
            return
        }
        // Экземпляр локальной серии: область изменений выбирается ЯВНО,
        // случайного «применить ко всем будущим» нет.
        if (taskEditorDialog.isEdit && taskEditorDialog.seriesOccurrence) {
            var scheduleChanged = taskEditorDialog._scheduleJson() !== taskEditorDialog._origScheduleJson
            var ruleChanged =
                JSON.stringify(ruleEditor.ruleMap()) !== taskEditorDialog._origRuleJson
            taskEditorDialog._scopeDialogObject.openForSave(
                scheduleChanged, ruleChanged,
                taskEditorDialog.seriesLinkedToGoogle,
                taskEditorDialog.remoteSplitEligible,
                taskEditorDialog.remoteSplitPending,
                taskEditorDialog.remoteSplitStatusText)
            return
        }
        // Новая задача с включённым повторением -> локальная серия.
        if (!taskEditorDialog.isEdit && taskEditorDialog.recurEnabled && !taskEditorDialog.recurringInstance) {
            if (vm.saveEditorAsSeries(taskEditorDialog._recurrencePayload()))
                taskEditorDialog._savedSuccessfully()
            return
        }
        var ok = vm.saveEditorWithTags(
            taskUid,
            titleField.text,
            notesArea.text,
            priorityRow.current,
            taskEditorDialog.schedMode !== "none",
            taskEditorDialog.schedMode === "allday",
            taskEditorDialog.schedMode !== "none" ? dateField.dateText : "",
            taskEditorDialog.schedMode === "timed" ? timeField.timeText : "",
            taskEditorDialog.schedMode === "timed" ? durationPicker.durationText : "",
            completedCheck.checked,
            tagPicker.selectedIds
        )
        if (ok)
            taskEditorDialog._savedSuccessfully()
    }

    Component {
        id: scopeDialogFactory
        SeriesScopeDialog {
            objectName: "seriesScopeDialog"
            onScopeChosen: scope => taskEditorDialog._saveScoped(scope)
        }
    }

    Component {
        id: remoteSplitDialogFactory
        RemoteSeriesSplitDialog {
            objectName: "remoteSeriesSplitDialog"
            vm: taskEditorDialog.vm
            onPlanCreated: taskEditorDialog._savedSuccessfully()
        }
    }

    Component {
        id: seriesGoogleLinkFactory
        SeriesGoogleLinkDialog {
            objectName: "seriesGoogleLinkDialog"
            vm: taskEditorDialog.vm
        }
    }

    function requestOccurrenceCancel() {
        if (!taskEditorDialog.seriesLinkedToGoogle || !taskEditorDialog.taskUid)
            return
        taskEditorDialog._prepareNestedPopups()
        taskEditorDialog._occurrenceCancelObject.openFor(
            taskEditorDialog.taskUid)
    }

    Component {
        id: occurrenceCancelFactory
        OccurrenceCancelConfirmation {
            objectName: "occurrenceCancelConfirmation"
            onConfirmed: uid => {
                if (taskEditorDialog.vm.deleteTask(uid))
                    taskEditorDialog.close()
            }
        }
    }

    Component {
        id: deleteSeriesConfirmFactory
        ConfirmDialog {
            objectName: "seriesDeleteConfirm"
            headerText: "Удалить серию?"
            message: "Будущие невыполненные экземпляры будут удалены. "
                     + "Выполненные экземпляры и прошлая история сохранятся."
            confirmText: "Удалить серию"
            onConfirmed: uid => {
                if (taskEditorDialog.vm.deleteSeries(uid))
                    taskEditorDialog.close()
            }
        }
    }

    Component {
        id: templatePickerFactory
        TemplatePicker {
            objectName: "taskTemplatePicker"
            onTemplateChosen: uid => {
                var data = taskEditorDialog.vm.templatePrefill(uid)
                if (data && data.exists)
                    taskEditorDialog.openFromTemplate(data)
            }
        }
    }

    ConfirmDialog {
        id: replaceDraft
        objectName: "editorReplaceDraft"
        property var pending
        headerText: "Заменить черновик?"
        message: "Шаблон заменит введённый текст и параметры задачи."
        confirmText: "Заменить"
        onConfirmed: taskEditorDialog._openTemplate(pending)
    }

    Dialog {
        id: compareDraft
        objectName: "editorDraftComparison"
        readonly property var conflict: taskEditorDialog.draftConflicts[0] || null
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        padding: 20
        width: Math.min(570, parent ? parent.width - 40 : 570)
        closePolicy: Popup.CloseOnEscape
        background: Panel { radius: Theme.radiusLarge }

        function describe(data) {
            if (!conflict || !data) return ""
            switch (conflict.key) {
            case "priority": return Theme.priorityName(data.priority)
            case "completed": return data.completed ? "Выполнено" : "В работе"
            case "mode":
                if (data.mode === "none") return "Без даты"
                return data.dateText + (data.mode === "allday" ? " · Весь день"
                       : " · " + data.timeText + " · " + data.durationText + " мин")
            case "tagIds":
                var tags = taskEditorDialog.vm.availableTags
                return data.tagIds.map(id => {
                    var tag = tags.find(item => Number(item.id) === Number(id))
                    return tag ? tag.name : "Удалённый тег"
                }).join(", ") || "Без тегов"
            case "rule":
                var payload = taskEditorDialog._recurrencePayload()
                payload.rule = data.rule
                var res = taskEditorDialog.vm.recurrenceSummary(payload)
                return res.ok ? res.summary : res.error
            default: return data[conflict.key] || "Пусто"
            }
        }

        contentItem: ColumnLayout {
            spacing: 12
            RowLayout {
                Layout.fillWidth: true
                Label {
                    Layout.fillWidth: true
                    text: compareDraft.conflict ? compareDraft.conflict.label : ""
                    font.pixelSize: Theme.fontTitle
                    font.weight: Font.DemiBold
                    color: Theme.textPrimary
                }
                IconButton { iconName: "close"; tip: "Решить позже"; onClicked: compareDraft.close() }
            }
            Label {
                text: "Выберите значение для формы. Задача изменится только после сохранения."
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: Theme.textSecondary
                font.pixelSize: Theme.fontBody
            }
            component Version: ColumnLayout {
                property bool mine: false
                Layout.fillWidth: true
                Label {
                    text: parent.mine ? "В черновике" : "В задаче сейчас"
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                }
                ScrollView {
                    id: preview
                    readonly property bool useMine: parent.mine
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(94, value.implicitHeight + 14)
                    clip: true
                    contentWidth: availableWidth
                    background: Rectangle { radius: Theme.radiusSmall; color: Theme.surfaceMuted }
                    TextEdit {
                        id: value
                        width: preview.availableWidth
                        padding: 7
                        readOnly: true
                        selectByMouse: true
                        textFormat: TextEdit.PlainText
                        wrapMode: TextEdit.Wrap
                        font.pixelSize: Theme.fontBody
                        color: Theme.textPrimary
                        text: compareDraft.conflict ? compareDraft.describe(preview.useMine
                              ? taskEditorDialog._draftPayload() : compareDraft.conflict.latest) : ""
                    }
                }
            }
            Version {}
            Version { mine: true }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                AppButton {
                    objectName: "draftUseCurrent"
                    variant: "secondary"
                    text: "Взять из задачи"
                    onClicked: taskEditorDialog.resolveDraftField(false)
                }
                AppButton {
                    objectName: "draftUseMine"
                    variant: "secondary"
                    text: "Оставить из черновика"
                    onClicked: taskEditorDialog.resolveDraftField(true)
                }
            }
        }
    }

    component FieldLabel: Label {
        font.pixelSize: Theme.fontCaption + 1
        font.weight: Font.Medium
        font.family: Theme.fontFamily
        color: Theme.textSecondary
        Layout.preferredWidth: 100
    }

    contentItem: ColumnLayout {
        spacing: taskEditorDialog.compact ? Theme.spacingSm : Theme.spacingMd

        // ---- шапка ----
        RowLayout {
            spacing: Theme.spacingSm
            Layout.fillWidth: true

            Rectangle {
                implicitWidth: 34
                implicitHeight: 34
                radius: Theme.radiusSmall
                color: Theme.accentSoft
                AppIcon {
                    anchors.centerIn: parent
                    name: taskEditorDialog.isEdit ? "edit" : "plus"
                    color: Theme.accent
                    size: 19
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.preferredHeight: 44
                spacing: 2
                Label {
                    text: taskEditorDialog.isEdit ? "Редактировать задачу" : "Новая задача"
                    font.pixelSize: Theme.fontTitle
                    font.family: Theme.fontFamily
                    font.weight: Font.DemiBold
                    color: Theme.textPrimary
                    Layout.fillWidth: true
                    elide: Text.ElideRight
                }
                Label {
                    objectName: "editorDraftNotice"
                    text: taskEditorDialog.draftRestored ? "Черновик восстановлен"
                        : taskEditorDialog.hasDraft ? "Изменения в черновике"
                        : "Ctrl+S для сохранения"
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: taskEditorDialog.draftRestored ? Theme.accent : Theme.textMuted
                }
            }
            SeriesBadge {
                compact: taskEditorDialog.hasDraft
                isLocalSeries: taskEditorDialog.seriesOccurrence
                isGoogleSeries: taskEditorDialog.recurringInstance
                isException: taskEditorDialog.seriesException
                Layout.alignment: Qt.AlignVCenter
            }
            AppButton {
                objectName: "editorDiscardDraft"
                text: "Сбросить черновик"
                visible: taskEditorDialog.hasDraft
                variant: "ghost"
                enabled: !taskEditorDialog.vm || !taskEditorDialog.vm.busy
                Accessible.name: "Сбросить черновик"
                onClicked: taskEditorDialog.discardDraft()
            }
            AppButton {
                visible: !taskEditorDialog.isEdit
                text: "Из шаблона"
                variant: "ghost"
                iconName: "template"
                Accessible.name: "Создать из шаблона"
                onClicked: taskEditorDialog.openTemplatePicker()
            }
            IconButton {
                iconName: "close"
                tip: "Закрыть (Esc)"
                onClicked: taskEditorDialog.close()
            }
        }

        Label {
            text: taskEditorDialog.draftStore ? taskEditorDialog.draftStore.storageError : ""
            visible: text.length > 0
            color: Theme.warningText
            font.pixelSize: Theme.fontCaption
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }

        RowLayout {
            visible: taskEditorDialog.draftConflicts.length > 0
            Layout.fillWidth: true
            Label {
                text: "Задача и черновик различаются. Выберите версию спорных полей."
                color: Theme.warningText
                font.pixelSize: Theme.fontBody
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
            AppButton {
                objectName: "editorCompareDraft"
                text: "Сравнить"
                onClicked: compareDraft.open()
            }
        }

        // Шапка, ошибки и действия закреплены. В длинной форме Tab и Shift+Tab
        // прокручивают только область полей до выбранного элемента.
        ScrollView {
            id: formScroll
            objectName: "editorFormScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            implicitHeight: formColumn.implicitHeight + 8
            contentHeight: implicitHeight
            contentWidth: availableWidth
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            ScrollBar.vertical.policy: ScrollBar.AsNeeded

            function revealFocus() {
                var win = formScroll.Window.window
                var field = win ? win.activeFocusItem : null
                if (!field || !taskEditorDialog.visible) return
                var node = field
                while (node && node !== formColumn) node = node.parent
                if (!node) return
                var top = field.mapToItem(formColumn, 0, 0).y
                var bottom = top + field.height + 8
                if (top < contentItem.contentY)
                    contentItem.contentY = Math.max(0, top)
                else if (bottom > contentItem.contentY + availableHeight)
                    contentItem.contentY = Math.min(contentHeight, bottom) - availableHeight
            }
            Connections {
                target: formScroll.Window.window
                enabled: taskEditorDialog.visible
                function onActiveFocusItemChanged() { Qt.callLater(formScroll.revealFocus) }
            }

            ColumnLayout {
                id: formColumn
                x: 4
                y: 4
                width: formScroll.availableWidth - 8
                spacing: taskEditorDialog.compact ? Theme.spacingSm : Theme.spacingMd

                AppButton {
                    objectName: "editorApplySlot"
                    visible: taskEditorDialog.slotDiffers
                    variant: "secondary"
                    iconName: "calendar"
                    text: taskEditorDialog._draftBaseData.mode === "none" ? "Убрать дату из черновика"
                          : visible && uiVm ? "Перенести черновик · " + uiVm.humanDate(taskEditorDialog._draftBaseData.dateText)
                          + ", " + (taskEditorDialog._draftBaseData.timeText || "весь день") : ""
                    onClicked: taskEditorDialog.applyRequestedSlot()
                }
                // ---- название: главное поле ----
                AppTextField {
                    id: titleField
                    objectName: "editorTitle"
                    placeholderText: "Что нужно сделать?"
                    Accessible.name: "Название задачи"
                    font.pixelSize: Theme.fontSubtitle + 1
                    Layout.fillWidth: true
                    onAccepted: taskEditorDialog.submit()
                    onTextChanged: taskEditorDialog._draftChanged()
                }

                // ---- заметки ----
                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: taskEditorDialog.compact ? 52 : 60
                    radius: Theme.radiusSmall
                    color: Theme.surface
                    border.color: notesArea.activeFocus ? Theme.accent : Theme.border
                    border.width: notesArea.activeFocus ? 1.6 : 1
                    Behavior on border.color { ColorAnimation { duration: 100 } }

                    ScrollView {
                        anchors.fill: parent
                        anchors.margins: 3
                        contentWidth: availableWidth
                        clip: true

                        B.TextArea {
                            id: notesArea
                            objectName: "editorNotes"
                            onTextChanged: taskEditorDialog._draftChanged()
                            placeholderText: "Заметки (необязательно)"
                            Accessible.name: "Заметки"
                            leftPadding: 9
                            topPadding: 6
                            Keys.priority: Keys.BeforeItem
                            Keys.onTabPressed: priorityChips.itemAt(0).forceActiveFocus(Qt.TabFocusReason)
                            Keys.onBacktabPressed: titleField.forceActiveFocus(Qt.BacktabFocusReason)
                            placeholderTextColor: Theme.textMuted
                            wrapMode: TextArea.Wrap
                            selectByMouse: true
                            font.pixelSize: Theme.fontBody
                            font.family: Theme.fontFamily
                            color: Theme.textPrimary
                            background: null
                        }
                    }
                }

                // ---- приоритет и «выполнено» ----
                RowLayout {
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true

                    FieldLabel { text: "Приоритет" }
                    Row {
                        id: priorityRow
                        objectName: "editorPriority"
                        property int current: 0
                        onCurrentChanged: taskEditorDialog._draftChanged()
                        spacing: Theme.spacingXs

                        Repeater {
                            id: priorityChips
                            model: ["Нет", "Низкий", "Средний", "Высокий"]
                            delegate: Rectangle {
                                id: prioChip
                                required property string modelData
                                required property int index

                                readonly property bool active: priorityRow.current === index
                                implicitHeight: 30
                                implicitWidth: prioRow.implicitWidth + 16
                                radius: Theme.radiusPill
                                color: active ? Theme.priorityBgColor(index)
                                     : prioHover.hovered ? Theme.surfaceHover : Theme.surface
                                border.color: active ? Theme.priorityColor(index) : Theme.border
                                border.width: 1
                                Behavior on color { ColorAnimation { duration: 90 } }

                                Row {
                                    id: prioRow
                                    anchors.centerIn: parent
                                    spacing: 5
                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: 8; height: 8; radius: 4
                                        color: prioChip.index > 0
                                               ? Theme.priorityColor(prioChip.index)
                                               : Theme.textMuted
                                    }
                                    Label {
                                        text: prioChip.modelData
                                        font.pixelSize: Theme.fontCaption + 1
                                        font.family: Theme.fontFamily
                                        font.weight: prioChip.active ? Font.DemiBold : Font.Medium
                                        color: prioChip.active ? Theme.textPrimary : Theme.textSecondary
                                    }
                                }
                                HoverHandler { id: prioHover; cursorShape: Qt.PointingHandCursor }
                                TapHandler {
                                    onTapped: {
                                        prioChip.forceActiveFocus()
                                        priorityRow.current = prioChip.index
                                    }
                                }
                                activeFocusOnTab: true
                                Keys.onReturnPressed: priorityRow.current = prioChip.index
                                Keys.onSpacePressed: priorityRow.current = prioChip.index
                                Accessible.role: Accessible.RadioButton
                                Accessible.name: "Приоритет: " + prioChip.modelData
                                Accessible.checked: prioChip.active
                                Accessible.focusable: true

                                Rectangle {
                                    anchors.fill: parent
                                    anchors.margins: -2
                                    radius: parent.radius
                                    color: "transparent"
                                    border.color: Theme.focusRing
                                    border.width: 2
                                    visible: prioChip.activeFocus
                                }
                            }
                        }
                    }
                    Item { Layout.fillWidth: true }
                    CheckBox {
                        id: completedCheck
                        objectName: "editorCompleted"
                        onCheckedChanged: taskEditorDialog._draftChanged()
                        text: "Выполнено"
                        visible: taskEditorDialog.isEdit
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                    }
                }

                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    FieldLabel { text: "Расписание" }
                    SegmentedControl {
                        current: taskEditorDialog.schedMode
                        enabled: !taskEditorDialog.recurringInstance
                        options: taskEditorDialog.recurEnabled ? [
                            { label: "Весь день", value: "allday" },
                            { label: "Со временем", value: "timed" }
                        ] : [
                            { label: "Без даты", value: "none" },
                            { label: "Весь день", value: "allday" },
                            { label: "Со временем", value: "timed" }
                        ]
                        onSelected: value => taskEditorDialog._setMode(value)
                    }
                    Item { Layout.fillWidth: true }
                    Switch {
                        id: recurSwitch
                        objectName: "editorRepeat"
                        visible: !taskEditorDialog.recurringInstance
                                 && (!taskEditorDialog.isEdit || taskEditorDialog.seriesOccurrence)
                        text: "Повторять"
                        font.pixelSize: Theme.fontBody
                        font.family: Theme.fontFamily
                        checked: taskEditorDialog.recurEnabled
                        // Экземпляр существующей серии не «выключается» из серии
                        // тумблером: серией управляют области изменений и действия
                        // «остановить/удалить серию».
                        enabled: !taskEditorDialog.isEdit || !taskEditorDialog.seriesOccurrence
                        Accessible.name: "Повторять задачу"
                        onToggled: {
                            taskEditorDialog.recurEnabled = checked
                            if (checked && taskEditorDialog.schedMode === "none")
                                taskEditorDialog._setMode("allday")
                            taskEditorDialog._updateRecurrenceSummary()
                        }
                    }
                }

                SchedulePresetBar {
                    visible: !taskEditorDialog.recurringInstance
                    // «Без даты» уже доступно в переключателе расписания.
                    presets: taskEditorDialog.vm ? taskEditorDialog.vm.editorPresets.filter(
                        p => p.id !== "unschedule" && (p.id !== "plus_hour" || taskEditorDialog.schedMode === "timed")
                    ) : []
                    plusHourEnabled: timeField.validTime
                    onTriggered: presetId => taskEditorDialog._applyPreset(presetId)
                    Layout.fillWidth: true
                    Layout.leftMargin: 100 + Theme.spacingSm
                }

                RowLayout {
                    visible: taskEditorDialog.schedMode !== "none"
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true
                    FieldLabel {
                        text: taskEditorDialog.schedMode === "timed" ? "Начало" : "Дата"
                    }
                    DatePickerField {
                        id: dateField
                        objectName: "editorDate"
                        enabled: !taskEditorDialog.recurringInstance
                        Layout.fillWidth: true
                        Layout.minimumWidth: 200
                        onDateTextChanged: {
                            taskEditorDialog._updateRecurrenceSummary()
                            taskEditorDialog._draftChanged()
                        }
                    }
                    TimePickerField {
                        id: timeField
                        objectName: "editorTime"
                        visible: taskEditorDialog.schedMode === "timed"
                        enabled: !taskEditorDialog.recurringInstance
                        Layout.preferredWidth: 104
                        onAccepted: taskEditorDialog.submit()
                        onTimeTextChanged: {
                            taskEditorDialog._updateRecurrenceSummary()
                            taskEditorDialog._draftChanged()
                        }
                    }
                    Label {
                        objectName: "editorEndTime"
                        visible: taskEditorDialog.schedMode === "timed"
                        text: durationPicker.customVisible && !durationPicker.validCustom ? ""
                              : taskEditorDialog.endTimePreview(timeField.timeText, durationPicker.durationText)
                        font.pixelSize: Theme.fontCaption + 1
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        Accessible.name: "Окончание " + text
                    }
                }

                RowLayout {
                    visible: taskEditorDialog.schedMode === "timed"
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true
                    FieldLabel {
                        text: "Длительность"
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 6
                    }
                    DurationPicker {
                        id: durationPicker
                        objectName: "editorDuration"
                        onDurationTextChanged: {
                            taskEditorDialog._updateRecurrenceSummary()
                            taskEditorDialog._draftChanged()
                        }
                        enabled: !taskEditorDialog.recurringInstance
                        presets: taskEditorDialog.vm ? taskEditorDialog.vm.durationPresets : []
                        Layout.fillWidth: true
                    }
                }

                Label {
                    visible: taskEditorDialog.recurEnabled && !taskEditorDialog.recurringInstance
                    text: "Часовой пояс: " + (taskEditorDialog.seriesTimezone
                          || (taskEditorDialog.vm ? taskEditorDialog.vm.localTimezoneName : ""))
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    Layout.fillWidth: true
                }

                Label {
                    visible: taskEditorDialog.seriesOccurrence && taskEditorDialog.seriesSummaryText.length > 0
                    text: "Серия: " + taskEditorDialog.seriesSummaryText
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textSecondary
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                SeriesOccurrenceBadge {
                    visible: taskEditorDialog.isEdit
                             && taskEditorDialog.seriesOccurrence
                             && taskEditorDialog.seriesLinkedToGoogle
                    Layout.alignment: Qt.AlignLeft
                }

                OccurrenceSyncStatus {
                    visible: taskEditorDialog.isEdit
                             && taskEditorDialog.seriesOccurrence
                             && taskEditorDialog.seriesLinkedToGoogle
                    statusCode: taskEditorDialog.occurrenceSyncStatus
                    statusText: taskEditorDialog.occurrenceSyncStatusText
                    Layout.fillWidth: true
                }

                Label {
                    visible: taskEditorDialog.isEdit
                             && taskEditorDialog.seriesOccurrence
                             && taskEditorDialog.seriesLinkedToGoogle
                    text: "Исходное время: " + taskEditorDialog.occurrenceOriginalSlot
                          + (taskEditorDialog.occurrenceRemoteStatus === "cancelled" ? " · Отменено в Google"
                             : taskEditorDialog.occurrenceRemoteStatus === "confirmed" ? " · Подтверждено в Google" : "")
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                    Accessible.name: text
                }

                RowLayout {
                    visible: taskEditorDialog.isEdit && taskEditorDialog.seriesOccurrence
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm
                    Label {
                        text: "Google: " + taskEditorDialog.seriesLinkStatus
                        font.pixelSize: Theme.fontCaption
                        font.family: Theme.fontFamily
                        color: Theme.textSecondary
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                        Accessible.name: text
                    }
                    AppButton {
                        text: "Google Calendar…"
                        iconName: "repeat"
                        variant: "secondary"
                        enabled: taskEditorDialog.vm ? !taskEditorDialog.vm.busy : true
                        Accessible.description:
                            "Предпросмотр данных и явные действия связи серии с Google Calendar"
                        onClicked: {
                            taskEditorDialog._prepareNestedPopups()
                            taskEditorDialog._seriesGoogleLinkObject.openFor(
                                taskEditorDialog.seriesUid)
                        }
                    }
                }

                RecurrenceRuleEditor {
                    id: ruleEditor
                    objectName: "editorRecurrence"
                    visible: taskEditorDialog.recurEnabled && !taskEditorDialog.recurringInstance
                             && (!taskEditorDialog.isEdit || taskEditorDialog.seriesOccurrence)
                    presets: taskEditorDialog.vm ? taskEditorDialog.vm.recurrencePresets : []
                    Layout.fillWidth: true
                    onRuleEdited: {
                        taskEditorDialog._updateRecurrenceSummary()
                        taskEditorDialog._draftChanged()
                    }
                }

                Label {
                    visible: taskEditorDialog.recurEnabled && !taskEditorDialog.isEdit
                    text: "Повторения создаются в Planner. Подключить серию к Google Calendar можно позже."
                    font.pixelSize: Theme.fontCaption
                    font.family: Theme.fontFamily
                    color: Theme.textMuted
                    wrapMode: Text.WordWrap
                    Layout.fillWidth: true
                }

                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
                TagPicker {
                    id: tagPicker
                    objectName: "editorTags"
                    onSelectedIdsChanged: taskEditorDialog._draftChanged()
                    Layout.fillWidth: true
                    availableTags: taskEditorDialog.vm ? taskEditorDialog.vm.availableTags : []
                    onCreateRequested: name => {
                        var result = taskEditorDialog.vm.createTag(name)
                        handleCreated(result)
                    }
                }

                // ---- предупреждение о повторяющемся событии ----
                RowLayout {
                    visible: taskEditorDialog.recurringInstance
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true

                    AppIcon { name: "info"; size: 15; color: Theme.warningText }
                    Label {
                        text: "Это экземпляр повторяющегося события Google Calendar: "
                              + "снять дату или перенести его нельзя."
                        font.pixelSize: Theme.fontCaption
                        font.family: Theme.fontFamily
                        color: Theme.warningText
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    visible: taskEditorDialog.isEdit && taskEditorDialog.linkedTask
                             && !taskEditorDialog.recurringInstance && !taskEditorDialog.seriesOccurrence
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true

                    AppIcon { name: "info"; size: 15; color: Theme.warningText }
                    Label {
                        text: "Эта задача связана с Google Calendar. Для повторения создайте новую серию."
                        font.pixelSize: Theme.fontCaption
                        font.family: Theme.fontFamily
                        color: Theme.warningText
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }

                // ---- активное удалённое разделение серии (Phase 3.2B3C1) ----
                RowLayout {
                    visible: taskEditorDialog.remoteSplitPending
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true

                    AppIcon { name: "repeat"; size: 15; color: Theme.warningText }
                    Label {
                        text: "Для серии выполняется разделение «этот и будущие» ("
                              + taskEditorDialog.remoteSplitStatusText + "). "
                              + "Правка определения серии и расписаний будущих "
                              + "экземпляров временно заблокирована."
                        font.pixelSize: Theme.fontCaption
                        font.family: Theme.fontFamily
                        color: Theme.warningText
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    visible: taskEditorDialog.remoteSplitRole !== ""
                    spacing: Theme.spacingSm
                    Layout.fillWidth: true

                    Badge {
                        objectName: "remoteSplitRoleBadge"
                        text: taskEditorDialog.remoteSplitRole === "source"
                              ? "Исходная серия разделения"
                              : "Серия-преемник разделения"
                        bg: Theme.accentSoft
                        fg: Theme.accent
                    }
                    Item { Layout.fillWidth: true }
                }
            }
        }

        // Ошибка видна даже в нижней части длинной формы.
        Rectangle {
            visible: errorLabel.text.length > 0
            Layout.fillWidth: true
            implicitHeight: errorLabel.implicitHeight + 2 * Theme.spacingSm
            radius: Theme.radiusSmall
            color: Theme.dangerSoft
            border.color: Qt.alpha(Theme.danger, 0.35)
            border.width: 1

            Label {
                id: errorLabel
                objectName: "editorValidationError"
                Accessible.role: Accessible.AlertMessage
                textFormat: Text.PlainText
                anchors.fill: parent
                anchors.margins: Theme.spacingSm
                text: taskEditorDialog.inputError || (taskEditorDialog.vm ? taskEditorDialog.vm.editorError : "")
                font.pixelSize: Theme.fontCaption
                font.family: Theme.fontFamily
                color: Theme.danger
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                ToolTip.visible: truncated && errorHover.hovered
                ToolTip.text: text
                HoverHandler { id: errorHover }
                verticalAlignment: Text.AlignVCenter
            }
        }

        // ---- действия: удаление отдельно слева, сохранение справа ----
        RowLayout {
            spacing: Theme.spacingSm
            Layout.fillWidth: true
            AppButton {
                visible: taskEditorDialog.isEdit && !taskEditorDialog.seriesOccurrence
                text: "Удалить"
                variant: "ghost"
                iconName: "trash"
                enabled: taskEditorDialog.vm ? !taskEditorDialog.vm.busy : true
                Accessible.description: "Удалить обычную задачу"
                onClicked: {
                    var uid = taskEditorDialog.taskUid
                    taskEditorDialog.close()
                    taskEditorDialog.deleteRequested(uid)
                }
            }
            AppButton {
                visible: taskEditorDialog.isEdit && taskEditorDialog.seriesOccurrence
                text: "Серия…"
                variant: "ghost"
                iconName: "snooze"
                enabled: taskEditorDialog.vm ? !taskEditorDialog.vm.busy : true
                Accessible.description:
                    "Остановить серию с этого экземпляра или удалить всю серию"
                onClicked: seriesMenu.open()

                AppMenu {
                    id: seriesMenu
                    width: 354
                    y: parent.height
                    MenuItem {
                        text: "Удалить только этот экземпляр…"
                        onTriggered: {
                            var uid = taskEditorDialog.taskUid
                            if (taskEditorDialog.seriesLinkedToGoogle) {
                                taskEditorDialog.requestOccurrenceCancel()
                            } else {
                                taskEditorDialog.close()
                                taskEditorDialog.deleteRequested(uid)
                            }
                        }
                    }
                    MenuItem {
                        text: "Дублировать как обычную задачу"
                        onTriggered: {
                            if (taskEditorDialog.vm.duplicateTask(
                                    taskEditorDialog.taskUid))
                                taskEditorDialog.close()
                        }
                    }
                    MenuSeparator {}
                    MenuItem {
                        text: "Остановить с этого экземпляра"
                        onTriggered: {
                            var uid = taskEditorDialog.taskUid
                            taskEditorDialog.close()
                            taskEditorDialog.vm.stopSeriesFromOccurrence(uid)
                        }
                    }
                    MenuItem {
                        text: "Удалить всю серию…"
                        onTriggered: {
                            taskEditorDialog._prepareNestedPopups()
                            taskEditorDialog._deleteSeriesConfirmObject.openFor(
                                taskEditorDialog.seriesUid)
                        }
                    }
                }
            }
            AppButton {
                visible: taskEditorDialog.isEdit
                         && !taskEditorDialog.seriesOccurrence
                text: "Дублировать"
                variant: "secondary"
                iconName: "plus"
                enabled: taskEditorDialog.vm ? !taskEditorDialog.vm.busy : true
                Accessible.name: "Дублировать редактируемую задачу"
                onClicked: {
                    if (taskEditorDialog.vm.duplicateTask(taskEditorDialog.taskUid))
                        taskEditorDialog.close()
                }
            }
            Item { Layout.fillWidth: true }
            AppButton {
                text: "Закрыть"
                variant: "ghost"
                onClicked: taskEditorDialog.close()
            }
            AppButton {
                objectName: "editorSubmit"
                text: taskEditorDialog.isEdit ? "Сохранить" : "Создать"
                variant: "primary"
                iconName: taskEditorDialog.isEdit ? "check" : "plus"
                enabled: taskEditorDialog.vm ? !taskEditorDialog.vm.busy : true
                onClicked: taskEditorDialog.submit()
            }
        }
    }
}
