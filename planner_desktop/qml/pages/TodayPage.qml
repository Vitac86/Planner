import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"
import "../theme"

Item {
    id: page
    property var session
    readonly property bool wide: uiVm.layoutModeFor(width) === "wide"
    readonly property bool compact: uiVm.layoutModeFor(width) === "compact"
    readonly property bool showCompletionStats: prefsVm.showCompletionStats
    readonly property var selectedIds: todayVm.selectedUids
    property var focusReturnItem: null
    readonly property bool inspecting: todayVm.selectedCount === 1 && !!selTask
    readonly property var rows: {
        var result = []
        for (var section of todayVm.agenda) {
            result.push({header: true, group: section.key, count: section.count,
                         folded: section.collapsed})
            for (var task of section.rows)
                result.push({group: section.key, task: task})
        }
        return result
    }

    function revealTimer() {
        page.clearSelection()
        if (page.wide) summaryScroll.contentItem.contentY = 0
        else timerPopup.open()
    }
    onWideChanged: {
        if (wide && inspectorDrawer.visible) inspectorDrawer.close()
        if (wide && timerPopup.visible) timerPopup.close()
    }
    onInspectingChanged: if (!inspecting && inspectorDrawer.visible) inspectorDrawer.close()
    // ---- выбор задачи живёт в ViewModel (todayVm.selectedUid/selectedTask) ----
    readonly property var selTask: todayVm.selectedTask
    readonly property bool dialogsOpen: editorDialog.visible
                                        || confirmDeleteDialog.visible
                                        || confirmBulkDeleteDialog.visible
                                        || dailyDialog.visible
                                        || snoozeMenu.visible
                                        || newTaskMenu.visible
                                        || inspectorDrawer.visible || quickAddItem.popupOpen
                                        || sortMenu.visible || timerPopup.visible

    function restoreFocus() {
        var item = focusReturnItem
        focusReturnItem = null
        if (item && item.visible && item.enabled)
            item.forceActiveFocus()
        else
            taskList.forceActiveFocus()
    }

    function selectTask(uid, ctrl, shift) {
        todayVm.selectTaskWithModifiers(uid, !!ctrl, !!shift)
        if (!page.wide && todayVm.selectedCount === 1 && !ctrl && !shift)
            inspectorDrawer.open()
        else if (todayVm.selectedCount > 1)
            inspectorDrawer.close()
    }

    // ---- функции для клавиатурных сокращений (вызываются из Main.qml) ----
    function focusQuickAdd() {
        taskList.positionViewAtBeginning()
        quickAddItem.focusInput()
    }
    function newTask() { editorDialog.openForCreate(todayVm.todayIso) }
    function newScheduledTask() { editorDialog.openForCreateScheduled() }
    // Ctrl+Alt+N: новая задача из шаблона (редактор + выбор шаблона).
    function newTaskFromTemplate() {
        editorDialog.openForCreate("")
        editorDialog.openTemplatePicker()
    }
    function openSelected() {
        if (todayVm.selectedUid !== "")
            editorDialog.openForEdit(todayVm.selectedUid)
    }
    function toggleSelected() {
        if (todayVm.selectedUid !== "")
            todayVm.toggleCompleted(todayVm.selectedUid)
    }
    function deleteSelected() {
        if (todayVm.selectedCount > 1)
            confirmBulkDeleteDialog.openFor("bulk")
        else if (todayVm.selectedUid !== "")
            confirmDeleteDialog.openFor(todayVm.selectedUid)
    }
    function duplicateSelected() {
        if (todayVm.selectedCount === 1)
            todayVm.duplicateTask(todayVm.selectedUids[0])
    }
    function clearSelection() {
        inspectorDrawer.close()
        todayVm.clearSelection()
    }

    ColumnLayout {
        id: body
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: page.compact ? 16 : 24
        anchors.bottomMargin: 8
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(page.width - (page.compact ? 32 : 48), page.wide ? 1240 : 860)
        spacing: page.compact ? 14 : 20

        PageHeader {
            Layout.fillWidth: true
            title: "Сегодня"
            subtitle: todayVm.headerDateText.charAt(0).toUpperCase() + todayVm.headerDateText.slice(1)
                      + (!page.wide && page.showCompletionStats && todayVm.dayProgress.total
                         ? "\nПрогресс дня · " + todayVm.dayProgress.done + " из " + todayVm.dayProgress.total
                           + " · " + todayVm.dayProgress.percent + "%" : "")
            IconButton {
                visible: !page.wide
                iconName: "timer"
                tip: "Таймер фокуса"
                onClicked: page.revealTimer()
            }
            AppButton {
                id: newTaskButton
                objectName: "todayNewTask"
                text: "Новая задача"
                iconName: "plus"
                variant: "primary"
                onClicked: {
                    page.focusReturnItem = newTaskButton
                    page.newTask()
                }
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "Задача на сегодня (Ctrl+N)"
            }
            AppButton {
                iconName: "chevron-down"
                Accessible.name: "Другие способы создания задачи"
                ToolTip.visible: hovered
                ToolTip.text: Accessible.name
                onClicked: newTaskMenu.open()
                AppMenu {
                    id: newTaskMenu
                    objectName: "todayNewTaskMenu"
                    width: 244
                    y: parent.height
                    x: parent.width - width
                    MenuItem { text: "Со временем"; onTriggered: page.newScheduledTask() }
                    MenuItem { text: "Без даты"; onTriggered: editorDialog.openForCreate("", true) }
                    MenuItem { text: "Регулярная задача…"; onTriggered: dailyDialog.openCreate() }
                    MenuItem { text: "Из шаблона…"; onTriggered: page.newTaskFromTemplate() }
                }
            }
        }
        RowLayout {
            Layout.fillHeight: true
            Layout.fillWidth: true
            spacing: 18

            ListView {
                id: taskList
                objectName: "todayList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                clip: true
                spacing: 8
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                keyNavigationEnabled: false
                model: page.rows
                readonly property real rowWidth: width - 8
                header: Item { width: taskList.rowWidth; height: controls.implicitHeight + 4 }
                footer: ColumnLayout {
                    width: taskList.rowWidth
                    spacing: 16
                    Item { implicitHeight: 2 }
                    Panel {
                        visible: page.rows.length === 0 && (!todayVm.dailyTotalCount || todayVm.agendaFilter !== "all")
                        Layout.fillWidth: true
                        implicitHeight: empty.implicitHeight + 56
                        EmptyState {
                            id: empty
                            anchors.centerIn: parent
                            width: parent.width - 48
                            iconName: filtered ? "search" : "today"
                            readonly property bool filtered: todayVm.agendaFilter !== "all"
                            text: filtered ? "Нет задач с таким фильтром" : "На сегодня планов пока нет"
                            hint: filtered ? "Попробуйте показать все задачи."
                                           : "Введите задачу выше. Добавьте «сегодня» или время, чтобы она появилась в плане дня."
                            actionText: filtered ? "Показать все" : "Запланировать задачу"
                            actionIcon: filtered ? "refresh" : "calendar"
                            onActionClicked: {
                                if (filtered) todayVm.setAgendaFilter("all")
                                else page.newScheduledTask()
                            }
                        }
                    }
                    DailyChecklist {
                        visible: !page.wide
                        Layout.fillWidth: true
                        onManageRequested: dailyDialog.openList()
                        onAddRequested: dailyDialog.openCreate()
                    }
                    Item { implicitHeight: 18 }
                }
                delegate: Loader {
                    id: entry
                    required property var modelData
                    width: taskList.rowWidth
                    sourceComponent: modelData.header ? groupLabel : taskRow
                    Component {
                        id: groupLabel
                        AbstractButton {
                            id: group
                            readonly property var dataRow: entry.modelData
                            readonly property bool late: dataRow.group === "overdue"
                            objectName: "section_" + dataRow.group
                            hoverEnabled: true
                            implicitHeight: 34
                            text: ({today: "План на сегодня", undated: "Без даты",
                                    overdue: "Просрочено", tomorrow: "Завтра"})[dataRow.group]
                            Accessible.name: (dataRow.folded ? "Развернуть " : "Свернуть ") + text
                            onClicked: todayVm.toggleSection(dataRow.group)
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            background: Rectangle {
                                radius: Theme.radiusSmall
                                color: group.hovered ? Theme.surfacePressed : "transparent"
                                border.color: group.visualFocus ? Theme.accent : "transparent"
                            }
                            contentItem: RowLayout {
                                spacing: Theme.spacingSm
                                Label {
                                    text: group.text
                                    font.pixelSize: 16
                                    font.weight: Font.DemiBold
                                    color: group.late ? Theme.danger : Theme.textPrimary
                                }
                                Badge {
                                    text: String(group.dataRow.count)
                                    bg: group.late ? Theme.dangerSoft : Theme.surfacePressed
                                    fg: group.late ? Theme.danger : Theme.textSecondary
                                }
                                AppIcon {
                                    name: group.dataRow.folded ? "chevron-right" : "chevron-down"
                                    color: Theme.textMuted
                                    size: 15
                                }
                                Item { Layout.fillWidth: true }
                                Label {
                                    visible: !page.wide && page.showCompletionStats && group.dataRow.group === "today"
                                    text: todayVm.completedTodayCount + " из " + todayVm.todayCount + " выполнено"
                                    font.pixelSize: 13
                                    color: Theme.textMuted
                                }
                            }
                        }
                    }
                    Component {
                        id: taskRow
                        TaskCard {
                            id: card
                            readonly property var row: entry.modelData.task
                            objectName: "todayCard_" + uid
                            uid: row.uid
                            title: row.title
                            notes: row.notes
                            timeLabel: row.timeLabel
                            isAllDay: row.isAllDay
                            priority: row.priority
                            completed: row.completed
                            hasPendingSync: row.hasPendingSync && settingsVm.googleConnected
                            isLinked: row.isLinked
                            isScheduled: row.isScheduled
                            isRecurring: row.isRecurring
                            isSeriesOccurrence: row.isSeriesOccurrence
                            isSeriesException: row.isSeriesException
                            tags: row.tags
                            tagOverflow: row.tagOverflow
                            actionsEnabled: !todayVm.busy
                            selected: page.selectedIds.indexOf(uid) >= 0
                            multiSelection: page.selectedIds.length > 1
                            overdue: entry.modelData.group === "overdue"
                            offerToday: overdue || !isScheduled
                            allowFocus: !page.session.started
                            onSelectionRequested: (uid, ctrl, shift) => page.selectTask(uid, ctrl, shift)
                            onToggled: uid => todayVm.toggleCompleted(uid)
                            onDuplicateRequested: uid => todayVm.duplicateTask(uid)
                            onPlanTodayRequested: uid => todayVm.applyTaskPreset(uid, "today")
                            onFocusRequested: title => {
                                page.session.start(title)
                                page.revealTimer()
                            }
                            onTagClicked: name => searchVm.openForTag(name)
                            onTagsRequested: uid => {
                                page.focusReturnItem = card
                                editorDialog.openForTags(uid)
                            }
                            onEditRequested: uid => {
                                page.focusReturnItem = card
                                editorDialog.openForEdit(uid)
                            }
                            onBulkDeleteRequested: confirmBulkDeleteDialog.openFor("bulk")
                            onDeleteRequested: uid => {
                                page.focusReturnItem = card
                                confirmDeleteDialog.openFor(uid)
                            }
                            onSnoozeRequested: (uid, anchor) => snoozeMenu.openFor(uid, anchor)
                        }
                    }
                }
            }

            Item {
                visible: page.wide
                Layout.preferredWidth: 300
                Layout.fillHeight: true
                TaskInspector {
                    anchors.fill: parent
                    visible: page.inspecting
                    task: page.selTask
                    busy: todayVm.busy
                    onTagsRequested: uid => editorDialog.openForTags(uid)
                    onTrackOverdueRequested: (uid, value) => todayVm.setTrackOverdue(uid, value)
                    snoozeActions: page.selTask ? todayVm.snoozeActionsFor(page.selTask.uid) : []
                    taskPresets: page.selTask ? todayVm.taskPresetsFor(page.selTask.uid) : []
                    onEditRequested: uid => editorDialog.openForEdit(uid)
                    onToggleRequested: uid => todayVm.toggleCompleted(uid)
                    onDeleteRequested: uid => confirmDeleteDialog.openFor(uid)
                    onDuplicateRequested: uid => todayVm.duplicateTask(uid)
                    onPostponeRequested: (uid, action) => todayVm.postponeTask(uid, action)
                    seriesSummary: page.selTask && page.selTask.isSeriesOccurrence
                                   ? todayVm.seriesSummaryFor(page.selTask.uid) : ""
                    onDuplicateSeriesRequested: seriesUid => todayVm.duplicateSeries(seriesUid)
                    onPresetRequested: (uid, presetId) => todayVm.applyTaskPreset(uid, presetId)
                    onPickRequested: uid => editorDialog.openForEdit(uid)
                    onCloseRequested: page.clearSelection()
                }
                ScrollView {
                    id: summaryScroll
                    anchors.fill: parent
                    visible: !page.inspecting
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: summaryScroll.availableWidth - 6
                        spacing: 16
                        DaySummary {
                            Layout.fillWidth: true
                            showStats: page.showCompletionStats
                            onRegularRequested: uid => { dailyDialog.openList(); dailyDialog.startEdit(uid) }
                            onEditRequested: uid => editorDialog.openForEdit(uid)
                        }
                        FocusPanel { Layout.fillWidth: true; session: page.session }
                        DailyChecklist {
                            Layout.fillWidth: true
                            onManageRequested: dailyDialog.openList()
                            onAddRequested: dailyDialog.openCreate()
                        }
                    }
                }
            }
        }
    }

    ColumnLayout {
        id: controls
        parent: taskList.headerItem
        width: taskList.rowWidth
        spacing: Theme.spacingLg
        QuickAdd {
            id: quickAddItem
            objectName: "quickAdd"
            compact: page.compact
            Layout.fillWidth: true
            // ListView anchors delegates across a header resize. Keep the
            // edited title and its submit button visible as details expand.
            onImplicitHeightChanged: Qt.callLater(function() {
                if (taskList.headerItem) taskList.positionViewAtBeginning()
            })
        }
        RowLayout {
            Layout.fillWidth: true
            SegmentedControl {
                current: todayVm.agendaFilter
                options: [
                    {label: "Все", value: "all"},
                    {label: "В работе", value: "active"},
                    {label: "Важные", value: "important"},
                    {label: "Готово", value: "done"}
                ]
                onSelected: value => todayVm.setAgendaFilter(value)
            }
            Item { Layout.fillWidth: true }
            AppButton {
                objectName: "agendaSort"
                iconName: "sort"
                text: todayVm.priorityFirst ? "По приоритету" : "По времени"
                onClicked: sortMenu.open()
                AppMenu {
                    id: sortMenu
                    y: parent.height
                    x: parent.width - width
                    width: 210
                    MenuItem { text: "По времени"; onTriggered: todayVm.setPriorityFirst(false) }
                    MenuItem { text: "По приоритету"; onTriggered: todayVm.setPriorityFirst(true) }
                }
            }
        }
        BulkActionToolbar {
            objectName: "todayBulkToolbar"
            onVisibleChanged: if (visible) Qt.callLater(taskList.positionViewAtBeginning)
            visible: page.selectedIds.length > 1
            vm: todayVm
            compact: page.compact
            Layout.fillWidth: true
            onDeleteRequested: confirmBulkDeleteDialog.openFor("bulk")
        }
    }
    Popup {
        id: timerPopup
        parent: Overlay.overlay
        anchors.centerIn: parent
        modal: true
        focus: true
        padding: 0
        width: 322
        background: Item {}
        contentItem: FocusPanel { session: page.session }
    }

    // ---- инспектор-панель для normal/compact ----
    Drawer {
        id: inspectorDrawer
        edge: Qt.RightEdge
        width: page.compact ? Math.min(page.width - 40, 360) : 360
        height: page.height
        interactive: visible

        onClosed: if (!page.wide) todayVm.clearSelection()

        background: Rectangle {
            color: Theme.surface
            border.color: Theme.border
            border.width: 1
        }

        TaskInspector {
            anchors.fill: parent
            anchors.margins: Theme.spacingSm
            visible: page.selTask !== null && page.selTask !== undefined
            task: page.selTask
            busy: todayVm.busy
            snoozeActions: page.selTask ? todayVm.snoozeActionsFor(page.selTask.uid) : []
            taskPresets: page.selTask ? todayVm.taskPresetsFor(page.selTask.uid) : []
            elevationOpacity: 0
            borderWidth: 0
            onTagsRequested: uid => { inspectorDrawer.close(); editorDialog.openForTags(uid) }
            onTrackOverdueRequested: (uid, value) => todayVm.setTrackOverdue(uid, value)
            onEditRequested: uid => { inspectorDrawer.close(); editorDialog.openForEdit(uid) }
            onToggleRequested: uid => todayVm.toggleCompleted(uid)
            onDeleteRequested: uid => { inspectorDrawer.close(); confirmDeleteDialog.openFor(uid) }
            onDuplicateRequested: uid => todayVm.duplicateTask(uid)
            onPostponeRequested: (uid, action) => todayVm.postponeTask(uid, action)
            seriesSummary: page.selTask && page.selTask.isSeriesOccurrence
                           ? todayVm.seriesSummaryFor(page.selTask.uid) : ""
            onDuplicateSeriesRequested: seriesUid => todayVm.duplicateSeries(seriesUid)
            onPresetRequested: (uid, presetId) => todayVm.applyTaskPreset(uid, presetId)
            onPickRequested: uid => {
                inspectorDrawer.close()
                editorDialog.openForEdit(uid)
            }
            onCloseRequested: inspectorDrawer.close()
        }
    }

    SnoozeMenu {
        id: snoozeMenu
        vm: todayVm
        onPickRequested: uid => editorDialog.openForEdit(uid)
        onClosed: {
            if (!editorDialog.visible)
                page.restoreFocus()
        }
    }

    TaskEditorDialog {
        id: editorDialog
        objectName: "todayEditorDialog"
        vm: todayVm
        onDeleteRequested: uid => confirmDeleteDialog.openFor(uid)
        // после закрытия диалога фокус возвращается к вызвавшему контролу
        onClosed: {
            if (!confirmDeleteDialog.visible)
                page.restoreFocus()
        }
    }

    DailyTasksDialog {
        id: dailyDialog
        objectName: "dailyTasksDialog"
    }

    ConfirmDialog {
        id: confirmDeleteDialog
        headerText: "Удалить задачу?"
        message: "Если задача связана с Google Calendar, событие также удалится при синхронизации."
        onConfirmed: uid => todayVm.deleteTask(uid)
        onClosed: page.restoreFocus()
    }
    ConfirmDialog {
        id: confirmBulkDeleteDialog
        headerText: "Удалить выбранные задачи?"
        message: "Будут удалены только выбранные видимые задачи. Связанные события Google будут удалены при следующей синхронизации."
        onConfirmed: todayVm.bulkDelete()
        onClosed: page.restoreFocus()
    }
}
