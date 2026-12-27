import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../components"
import "../theme"

// Phase 2.1 Calendar: hourly day/work-week/week grid plus the preserved agenda,
// daily checklist, shared editor/actions, day summary, and inspector.
Item {
    id: page

    readonly property string layoutMode: uiVm.layoutModeFor(width)
    readonly property bool wide: layoutMode === "wide"
    readonly property bool compact: layoutMode === "compact"
    readonly property var selTask: calendarVm.selectedTask
    readonly property var selectedUids: calendarVm.selectedUids
    readonly property bool interacting: calendarVm.dragging || calendarVm.resizing
    property bool extendingSelection: false
    readonly property bool inspecting: !!selTask && !calendarVm.hasMultiSelection
                                       && !interacting && !extendingSelection
    readonly property bool smallToolbar: width < 840
    readonly property bool bulk: calendarVm.hasMultiSelection && !interacting
    readonly property bool dialogsOpen: editorDialog.visible
                                        || confirmDeleteDialog.visible
                                        || confirmBulkDeleteDialog.visible
                                        || occurrenceMoveConfirm.visible
                                        || snoozeMenu.visible
                                        || newTaskMenu.visible
                                        || undatedDrawer.visible || inspectorDrawer.visible
    readonly property bool gridFocused: timeGrid.gridFocused
    property bool agendaExpanded: false
    property var focusReturnItem: null
    property string selectedGridDate: ""
    property int selectedGridMinute: -1

    readonly property string selectedTime: selectedGridMinute < 0 ? ""
        : String(Math.floor(selectedGridMinute / 60)).padStart(2, "0")
          + ":" + String(selectedGridMinute % 60).padStart(2, "0")

    onWideChanged: {
        if (wide && inspectorDrawer.visible) inspectorDrawer.close()
        if (wide && undatedDrawer.visible) undatedDrawer.close()
    }
    onLayoutModeChanged: calendarVm.setResponsiveMode(layoutMode)
    Component.onCompleted: calendarVm.setResponsiveMode(layoutMode)
    onVisibleChanged: if (visible) timeGrid.ensureInitialScroll(false)

    function resetTime() {
        selectedGridMinute = -1
        selectedGridDate = ""
    }
    function selectTime(dateText, minute) {
        calendarVm.clearSelection()
        calendarVm.selectDate(dateText)
        selectedGridDate = dateText
        selectedGridMinute = minute
        timeGrid.forceActiveFocus()
    }
    function suggestTime() {
        var time = calendarVm.suggestFreeTime()
        if (time) {
            var minute = Number(time.slice(0, 2)) * 60 + Number(time.slice(3))
            selectTime(calendarVm.selectedDateText, minute)
            timeGrid.scrollToMinute(minute)
            newScheduledTask()
        }
    }
    function selectGridEvent(uid, dateText) {
        page.extendingSelection = false
        calendarVm.selectDate(dateText)
        calendarVm.selectEvent(uid)
        if (!page.wide && calendarVm.selectedUid === uid)
            inspectorDrawer.open()
    }
    function openDaily(uid, dateText) {
        page.extendingSelection = false
        page.resetTime()
        inspectorDrawer.close()
        calendarVm.selectDailyDate(dateText)
        page.agendaExpanded = true
        Qt.callLater(dailyList.reveal, uid)
    }

    Timer {
        interval: 60000
        repeat: true
        running: page.visible
        onTriggered: calendarVm.refreshCurrentTime()
    }

    Connections {
        target: calendarVm
        function onSelectionChanged() {
            if (calendarVm.selectedDateText !== page.selectedGridDate)
                page.resetTime()
        }
        function onSelectedTaskChanged() {
            if (calendarVm.selectedUid) page.resetTime()
        }
        function onGridConfigChanged() {
            page.resetTime()
            timeGrid.ensureInitialScroll(true)
        }
        function onOccurrenceScheduleConfirmationRequested() {
            occurrenceMoveConfirm.accepted = false
            occurrenceMoveConfirm.openFor(calendarVm.selectedUid)
        }
    }

    function restoreFocus() {
        var item = focusReturnItem
        focusReturnItem = null
        if (item && item.visible && item.enabled)
            item.forceActiveFocus()
        else
            timeGrid.forceActiveFocus()
    }

    function selectTask(uid, ctrl, shift) {
        page.extendingSelection = !!ctrl || !!shift
        calendarVm.selectTaskWithModifiers(uid, !!ctrl, !!shift)
        if (!page.wide && calendarVm.selectedCount === 1 && !ctrl && !shift)
            inspectorDrawer.open()
        else if (calendarVm.selectedCount > 1)
            inspectorDrawer.close()
    }

    function editTags(uid) {
        if (inspectorDrawer.visible)
            inspectorDrawer.close()
        editorDialog.openForTags(uid)
    }

    function editEvent(uid) {
        if (inspectorDrawer.visible)
            inspectorDrawer.close()
        editorDialog.openForEdit(uid)
    }

    function newTask() { editorDialog.openForCreate(calendarVm.selectedDateText) }
    function newScheduledTask() {
        editorDialog.openForCreateScheduled(calendarVm.selectedDateText, page.selectedTime)
    }
    // Ctrl+Alt+N: новая задача из шаблона (редактор + выбор шаблона).
    function newTaskFromTemplate() {
        editorDialog.openForCreate(calendarVm.selectedDateText)
        editorDialog.openTemplatePicker()
    }
    function openSelected() {
        if (calendarVm.selectedUid !== "")
            editEvent(calendarVm.selectedUid)
        else if (page.selectedTime)
            newScheduledTask()
    }
    function toggleSelected() {
        if (calendarVm.selectedUid !== "")
            calendarVm.toggleCompleted(calendarVm.selectedUid)
    }
    function deleteSelected() {
        if (calendarVm.selectedCount > 1)
            confirmBulkDeleteDialog.openFor("bulk")
        else if (calendarVm.selectedUid !== "")
            confirmDeleteDialog.openFor(calendarVm.selectedUid)
    }
    function duplicateSelected() {
        if (!calendarVm.hasMultiSelection && calendarVm.selectedUid)
            calendarVm.duplicateTask(calendarVm.selectedUid)
    }
    function clearSelection() {
        resetTime()
        inspectorDrawer.close()
        calendarVm.clearSelection()
    }
    function cancelInteraction() {
        if (calendarVm.dragging || calendarVm.resizing) {
            calendarVm.cancelInteraction()
            timeGrid.forceActiveFocus()
            return true
        }
        return false
    }
    function moveSelectedMinutes(delta) { calendarVm.moveSelectedByMinutes(delta) }
    function moveSelectedDays(delta) { calendarVm.moveSelectedByDays(delta) }
    function resizeSelectedMinutes(delta) { calendarVm.resizeSelectedByMinutes(delta) }
    function convertSelectedToAllDay() { calendarVm.convertSelectedToAllDay() }
    function unscheduleSelected() { calendarVm.unscheduleSelected() }
    function _inside(item, point) {
        return item && item.visible && point.x >= 0 && point.y >= 0
               && point.x <= item.width && point.y <= item.height
    }
    function routeGridPointerToUndated(x, y, shift) {
        var target = page.wide ? undatedWide : undatedDrawerPanel
        if (!target || !target.visible || (!page.wide && !undatedDrawer.visible))
            return
        var point = timeGrid.mapToItem(target, x, y)
        if (page._inside(target, point))
            calendarVm.updateDragTarget("undated_panel", "", 0, 0, shift)
    }
    function routeUndatedPointer(panel, x, y, shift) {
        var point = panel.mapToItem(timeGrid, x, y)
        timeGrid.updateInteractionPointer(point.x, point.y, shift)
    }
    function selectUndatedTask(uid, ctrl, shift) {
        if (undatedDrawer.visible && !ctrl && !shift)
            undatedDrawer.close()
        page.selectTask(uid, ctrl, shift)
    }
    function selectPrevDay() { calendarVm.previousDay() }
    function selectNextDay() { calendarVm.nextDay() }
    function selectPrevPeriod() { calendarVm.previousPeriod() }
    function selectNextPeriod() { calendarVm.nextPeriod() }
    function selectPrevEvent() {
        page.extendingSelection = false
        calendarVm.selectPreviousEvent()
        timeGrid.revealSelectedEvent()
    }
    function selectNextEvent() {
        page.extendingSelection = false
        calendarVm.selectNextEvent()
        timeGrid.revealSelectedEvent()
    }
    function goToToday() {
        resetTime()
        calendarVm.goToToday()
        timeGrid.ensureInitialScroll(true)
    }

    Connections {
        target: calendarVm
        function onEditEventRequested(uid) { page.editEvent(uid) }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: page.compact ? Theme.spacingLg : Theme.spacingXl
        spacing: page.compact ? Theme.spacingSm : Theme.spacingMd

        PageHeader {
            title: "Календарь"
            subtitle: calendarVm.periodTitle
            stackActions: page.width < 535
            Layout.fillWidth: true

            AppButton {
                text: ""
                variant: "secondary"
                iconName: "chevron-left"
                Accessible.name: "Предыдущий период"
                onClicked: calendarVm.previousPeriod()
                ToolTip.visible: hovered
                ToolTip.text: "Предыдущий период · Page Up"
            }
            AppButton {
                text: "Сегодня"
                variant: calendarVm.isCurrentWeek ? "ghost" : "secondary"
                Accessible.name: "Перейти к сегодняшнему дню"
                onClicked: page.goToToday()
            }
            AppButton {
                text: ""
                variant: "secondary"
                iconName: "chevron-right"
                Accessible.name: "Следующий период"
                onClicked: calendarVm.nextPeriod()
                ToolTip.visible: hovered
                ToolTip.text: "Следующий период · Page Down"
            }
            AppButton {
                id: newTaskButton
                text: page.compact ? "" : "Задача"
                variant: "primary"
                iconName: "plus"
                Accessible.name: "Создать задачу на выбранный день"
                onClicked: newTaskMenu.open()
                ToolTip.visible: page.compact && hovered
                ToolTip.text: "Задача на выбранный день"

                AppMenu {
                    id: newTaskMenu
                    objectName: "calendarNewTaskMenu"
                    y: parent.height
                    width: 250
                    x: parent.width - width
                    MenuItem {
                        text: "На весь день"
                        onTriggered: page.newTask()
                    }
                    MenuItem {
                        text: page.selectedTime ? "На " + page.selectedTime : "Указать время"
                        onTriggered: page.newScheduledTask()
                    }
                    MenuItem {
                        text: "Найти свободное время"
                        onTriggered: page.suggestTime()
                    }
                    MenuSeparator {}
                    MenuItem {
                        text: "Из шаблона…"
                        onTriggered: page.newTaskFromTemplate()
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            spacing: Theme.spacingSm

            CalendarViewModeSwitch {
                options: calendarVm.displayModeOptions
                current: calendarVm.displayMode
                compact: page.width < 600
                onSelected: value => calendarVm.setDisplayMode(value)
            }
            Item { Layout.fillWidth: true }
            Label {
                visible: page.wide && !page.interacting && !page.selectedTime && !page.bulk
                text: "Двойной щелчок по сетке откроет новую задачу"
                font.pixelSize: Theme.fontCaption
                color: Theme.textMuted
                elide: Text.ElideRight
                Layout.minimumWidth: 0
            }
            AppButton {
                objectName: "calendarTimeAction"
                visible: !page.interacting && !page.bulk
                text: page.selectedTime ? "На " + page.selectedTime
                      : page.smallToolbar ? "" : "Найти время"
                iconName: page.selectedTime ? "plus" : "clock"
                variant: page.selectedTime ? "primary" : "secondary"
                enabled: !calendarVm.busy
                onClicked: page.selectedTime ? page.newScheduledTask() : page.suggestTime()
                ToolTip.visible: hovered
                ToolTip.delay: 350
                ToolTip.text: page.selectedTime
                    ? "Создать задачу на " + page.selectedTime + " · Enter"
                    : "Найти свободные " + prefsVm.defaultDurationMinutes
                      + " мин в рабочие часы выбранного дня"
                Accessible.name: ToolTip.text
            }
            InteractionHint {
                visible: page.interacting && text.length > 0
                text: calendarVm.proposalMessage
                valid: calendarVm.proposalValid
                Layout.minimumWidth: 0
                Layout.maximumWidth: page.smallToolbar ? 170 : 320
            }
            AppButton {
                visible: !page.wide && !page.interacting
                text: page.smallToolbar ? "" : "Без даты (" + calendarVm.undatedTaskCount + ")"
                iconName: "inbox"
                variant: undatedDrawer.visible ? "secondary" : "ghost"
                Accessible.name: "Открыть задачи без даты, "
                                 + calendarVm.undatedTaskCount
                onClicked: {
                    inspectorDrawer.close()
                    undatedDrawer.open()
                }
                ToolTip.visible: page.smallToolbar && hovered
                ToolTip.text: "Без даты (" + calendarVm.undatedTaskCount + ")"
            }
            AppButton {
                objectName: "calendarAgendaToggle"
                text: page.smallToolbar ? "" : "План дня"
                iconName: "note"
                variant: page.agendaExpanded ? "secondary" : "ghost"
                Accessible.name: page.agendaExpanded ? "Скрыть план дня" : "Показать план дня"
                onClicked: {
                    if (page.bulk) calendarVm.clearSelection()
                    page.agendaExpanded = !page.agendaExpanded
                }
                ToolTip.visible: hovered
                ToolTip.delay: 350
                ToolTip.text: page.agendaExpanded ? "Скрыть план дня" : "Задачи и регулярные дела"
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            spacing: Theme.spacingLg

            ColumnLayout {
                id: calendarArea
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumWidth: 0
                Layout.minimumHeight: 0
                spacing: Theme.spacingSm

                Panel {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: !page.bulk
                    Layout.minimumHeight: 0
                    clip: true
                    elevationOpacity: 0.08

                    CalendarTimeGrid {
                        id: timeGrid
                        anchors.fill: parent
                        anchors.margins: 1
                        days: calendarVm.gridDays
                        currentTimeData: calendarVm.currentTimeIndicator
                        selectedUid: calendarVm.selectedUid
                        selectedMinute: page.selectedGridMinute
                        visibleStartHour: calendarVm.visibleStartHour
                        visibleEndHour: calendarVm.visibleEndHour
                        initialScrollMinute: calendarVm.initialScrollMinute
                        compact: page.compact
                        actionsEnabled: !calendarVm.busy
                        dragging: calendarVm.dragging
                        resizing: calendarVm.resizing
                        dropPreview: calendarVm.dropPreviewGeometry
                        resizePreview: calendarVm.resizePreview
                        onDaySelected: index => {
                            page.clearSelection()
                            calendarVm.selectDay(index)
                        }
                        onDayOverviewRequested: index => {
                            page.clearSelection()
                            calendarVm.selectDay(index)
                            calendarVm.setFilter("all")
                            page.agendaExpanded = true
                            dayList.positionViewAtBeginning()
                        }
                        onEventSelected: (uid, dateText) => page.selectGridEvent(uid, dateText)
                        onDailyRequested: (uid, dateText) => page.openDaily(uid, dateText)
                        onEventEditRequested: uid => page.editEvent(uid)
                        onEmptyTimeSelected: (dateText, minute) => page.selectTime(dateText, minute)
                        onEmptyTimeActivated: (dateText, minute) => {
                            page.selectTime(dateText, minute)
                            page.newScheduledTask()
                        }
                        onDragStarted: (uid, sourceKind) =>
                            calendarVm.beginDrag(uid, sourceKind)
                        onDragTargetUpdated: (kind, x, y, width, height, shift) =>
                            calendarVm.updateDragPointer(kind, x, y, width, height, shift)
                        onDragFinished: calendarVm.commitDrop()
                        onDragCanceled: calendarVm.cancelDrag()
                        onInteractionPointerObserved: (x, y, shift) =>
                            page.routeGridPointerToUndated(x, y, shift)
                        onResizeStarted: (uid, edge) => calendarVm.beginResize(uid, edge)
                        onResizeTargetUpdated: (dateText, y, height, shift) =>
                            calendarVm.updateResize(dateText, y, height, shift)
                        onResizeFinished: calendarVm.commitResize()
                        onResizeCanceled: calendarVm.cancelResize()
                    }
                }

                // Existing agenda/checklist survives as a collapsible lower section.
                Panel {
                    id: agendaPanel
                    objectName: "calendarAgendaPanel"
                    visible: page.agendaExpanded || page.bulk
                    Layout.fillWidth: true
                    Layout.fillHeight: page.bulk
                    Layout.preferredHeight: Math.min(300, Math.max(210, calendarArea.height - 212))
                    Layout.minimumHeight: 0
                    elevationOpacity: 0.07

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Theme.spacingMd
                        spacing: Theme.spacingSm

                        RowLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: Theme.spacingSm

                            ColumnLayout {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 1
                                Label {
                                    text: calendarVm.selectedDayTitle
                                    font.pixelSize: Theme.fontSubtitle
                                    font.family: Theme.fontFamily
                                    font.weight: Font.DemiBold
                                    color: Theme.textPrimary
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                                Label {
                                    text: "Выполнено " + calendarVm.selectedCompletedCount + " из "
                                          + calendarVm.selectedTaskTotal + " · Регулярные " + calendarVm.selectedDailyCount
                                    font.pixelSize: Theme.fontCaption
                                    font.family: Theme.fontFamily
                                    color: Theme.textMuted
                                    elide: Text.ElideRight
                                    Layout.fillWidth: true
                                }
                            }
                            AppButton {
                                text: ""
                                iconName: "plus"
                                variant: "ghost"
                                Accessible.name: "Создать задачу на выбранный день"
                                onClicked: page.newTask()
                            }
                        }

                        Flickable {
                            Layout.fillWidth: true
                            implicitHeight: 38
                            contentWidth: agendaFilters.implicitWidth
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            flickableDirection: Flickable.HorizontalFlick

                            SegmentedControl {
                                id: agendaFilters
                                current: calendarVm.filterMode
                                options: page.compact
                                    ? [
                                        { label: "Все", value: "all" },
                                        { label: "Актив.", value: "active" },
                                        { label: "Готовые", value: "completed" },
                                        { label: "Регул.", value: "daily" }
                                      ]
                                    : [
                                        { label: "Все", value: "all", count: calendarVm.selectedTaskTotal },
                                        { label: "Активные", value: "active", count: calendarVm.selectedActiveCount },
                                        { label: "Выполненные", value: "completed", count: calendarVm.selectedCompletedCount },
                                        { label: "Регулярные", value: "daily", count: calendarVm.selectedDailyCount }
                                      ]
                                onSelected: value => calendarVm.setFilter(value)
                            }
                        }

                        BulkActionToolbar {
                            objectName: "calendarBulkToolbar"
                            visible: calendarVm.selectedCount > 1
                            vm: calendarVm
                            compact: page.compact
                            Layout.fillWidth: true
                            onDeleteRequested: confirmBulkDeleteDialog.openFor("bulk")
                        }

                        Item {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: 0
                            clip: true

                            ListView {
                                id: dayList
                                anchors.fill: parent
                                clip: true
                                spacing: Theme.spacingSm
                                visible: calendarVm.filterMode !== "daily"
                                         && calendarVm.selectedDayTasks.length > 0
                                model: calendarVm.selectedDayTasks
                                boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar {}

                                delegate: TaskCard {
                                    id: agendaCard
                                    required property var modelData
                                    width: dayList.width
                                    uid: modelData.uid
                                    title: modelData.title
                                    notes: modelData.notes
                                    timeLabel: modelData.timeLabel
                                    isAllDay: modelData.isAllDay
                                    priority: modelData.priority
                                    completed: modelData.completed
                                    hasPendingSync: modelData.hasPendingSync && settingsVm.googleConnected
                                    isLinked: modelData.isLinked
                                    isScheduled: modelData.isScheduled
                                    isRecurring: modelData.isRecurring
                                    isSeriesOccurrence: !!modelData.isSeriesOccurrence
                                    isSeriesException: !!modelData.isSeriesException
                                    tags: modelData.tags || []
                                    tagOverflow: modelData.tagOverflow || 0
                                    actionsEnabled: !calendarVm.busy
                                    selected: page.selectedUids.indexOf(modelData.uid) >= 0
                                    multiSelection: page.bulk
                                    onBulkDeleteRequested: confirmBulkDeleteDialog.openFor("bulk")
                                    onSelectionRequested: (uid, ctrl, shift) => page.selectTask(uid, ctrl, shift)
                                    onToggled: uid => calendarVm.toggleCompleted(uid)
                                    onDuplicateRequested: uid => calendarVm.duplicateTask(uid)
                                    onTagClicked: name => searchVm.openForTag(name)
                                    onTagsRequested: uid => page.editTags(uid)
                                    onEditRequested: uid => page.editEvent(uid)
                                    onDeleteRequested: uid => confirmDeleteDialog.openFor(uid)
                                    onSnoozeRequested: (uid, anchor) => snoozeMenu.openFor(uid, anchor)
                                }
                            }

                            ListView {
                                id: dailyList
                                objectName: "calendarDailyList"
                                anchors.fill: parent
                                clip: true
                                spacing: Theme.spacingSm
                                visible: calendarVm.filterMode === "daily" && count > 0
                                model: calendarVm.selectedDayDailyTasks
                                boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar {}

                                function reveal(uid) {
                                    if (!visible) return
                                    for (var i = 0; i < count; ++i) {
                                        if (model[i].uid !== uid) continue
                                        currentIndex = i
                                        positionViewAtIndex(i, ListView.Contain)
                                        forceActiveFocus()
                                        return
                                    }
                                }
                                function toggle(uid) {
                                    if (calendarVm.toggleDailyCompleted(uid))
                                        Qt.callLater(dailyList.reveal, uid)
                                }
                                Keys.onSpacePressed: if (currentItem) toggle(currentItem.modelData.uid)
                                Keys.onReturnPressed: if (currentItem) toggle(currentItem.modelData.uid)
                                Keys.onEnterPressed: if (currentItem) toggle(currentItem.modelData.uid)

                                delegate: Rectangle {
                                    required property var modelData
                                    objectName: "calendarDaily_" + modelData.uid
                                    readonly property bool focused: ListView.isCurrentItem && dailyList.activeFocus
                                    width: dailyList.width
                                    implicitHeight: 48
                                    radius: Theme.radiusSmall
                                    color: modelData.done ? Theme.successSoft : Theme.surfaceMuted
                                    border.color: focused ? Theme.focusRing
                                                  : modelData.done ? Theme.successSoftBorder : Theme.border
                                    border.width: focused ? 2 : 1

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: Theme.spacingMd
                                        anchors.rightMargin: Theme.spacingMd
                                        spacing: Theme.spacingSm
                                        Rectangle {
                                            implicitWidth: 22
                                            implicitHeight: 22
                                            radius: 7
                                            color: modelData.done ? Theme.success : "transparent"
                                            border.color: modelData.done ? Theme.success : Theme.borderStrong
                                            AppIcon {
                                                anchors.centerIn: parent
                                                visible: modelData.done
                                                name: "check"
                                                size: 14
                                                color: Theme.textOnAccent
                                            }
                                        }
                                        Label {
                                            text: (modelData.timeLabel ? modelData.timeLabel + " · " : "")
                                                  + modelData.title
                                            font.pixelSize: Theme.fontBody
                                            font.family: Theme.fontFamily
                                            font.strikeout: modelData.done
                                            color: modelData.done ? Theme.success : Theme.textPrimary
                                            elide: Text.ElideRight
                                            Layout.fillWidth: true
                                        }
                                        Badge { text: "регулярная"; fg: Theme.accent; bg: Theme.accentSoft }
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: dailyList.toggle(modelData.uid)
                                    }
                                    Accessible.role: Accessible.CheckBox
                                    Accessible.name: modelData.title
                                    Accessible.checked: modelData.done
                                    Accessible.onPressAction: dailyList.toggle(modelData.uid)
                                }
                            }

                            Column {
                                anchors.centerIn: parent
                                visible: !dayList.visible && !dailyList.visible
                                spacing: Theme.spacingSm
                                Label {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: calendarVm.filterMode === "daily" ? "Нет регулярных дел на этот день"
                                          : calendarVm.selectedTaskTotal === 0 ? "В плане пока нет задач"
                                          : "Нет задач по выбранному фильтру"
                                    color: Theme.textSecondary
                                    font.pixelSize: Theme.fontBody
                                }
                                AppButton {
                                    visible: calendarVm.filterMode !== "daily" && parent.parent.height >= 64
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: calendarVm.selectedTaskTotal > 0 ? "Показать все" : "Создать задачу"
                                    variant: "ghost"
                                    onClicked: calendarVm.selectedTaskTotal > 0
                                               ? calendarVm.setFilter("all") : page.newTask()
                                }
                            }
                        }
                    }
                }
            }

            // A single rail leaves the whole week visible, even at 1240 px.
            ColumnLayout {
                visible: page.wide
                Layout.preferredWidth: 300
                Layout.maximumWidth: 300
                Layout.minimumWidth: 300
                Layout.fillHeight: true
                Layout.minimumHeight: 0
                spacing: Theme.spacingMd

                TaskInspector {
                    visible: page.inspecting
                    task: page.selTask
                    busy: calendarVm.busy
                    snoozeActions: page.selTask
                                   ? calendarVm.snoozeActionsFor(page.selTask.uid) : []
                    taskPresets: page.selTask
                                 ? calendarVm.taskPresetsFor(page.selTask.uid) : []
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    onTagsRequested: uid => page.editTags(uid)
                    onEditRequested: uid => page.editEvent(uid)
                    onTrackOverdueRequested: (uid, value) => calendarVm.setTrackOverdue(uid, value)
                    onToggleRequested: uid => calendarVm.toggleCompleted(uid)
                    onDeleteRequested: uid => confirmDeleteDialog.openFor(uid)
                    onDuplicateRequested: uid => calendarVm.duplicateTask(uid)
                    onPostponeRequested: (uid, action) => calendarVm.postponeTask(uid, action)
                    seriesSummary: page.selTask && page.selTask.isSeriesOccurrence
                                   ? calendarVm.seriesSummaryFor(page.selTask.uid) : ""
                    onDuplicateSeriesRequested: seriesUid => calendarVm.duplicateSeries(seriesUid)
                    onPresetRequested: (uid, presetId) => calendarVm.applyTaskPreset(uid, presetId)
                    onPickRequested: uid => page.editEvent(uid)
                    onCloseRequested: page.clearSelection()
                }

                Panel {
                    visible: !page.inspecting && !page.agendaExpanded
                    Layout.fillWidth: true
                    implicitHeight: summaryColumn.implicitHeight + 2 * Theme.spacingLg

                    ColumnLayout {
                        id: summaryColumn
                        anchors.fill: parent
                        anchors.margins: Theme.spacingLg
                        spacing: Theme.spacingSm
                        RowLayout {
                            Layout.fillWidth: true
                            Label {
                                text: calendarVm.selectedDayTitle
                                font.pixelSize: Theme.fontSubtitle
                                font.weight: Font.DemiBold
                                color: Theme.textPrimary
                                Layout.fillWidth: true
                            }
                            Badge {
                                text: "Осталось " + calendarVm.selectedActiveCount
                                fg: Theme.accent
                                bg: Theme.accentSoft
                            }
                        }
                        Label {
                            text: "Выполнено " + calendarVm.selectedCompletedCount
                                  + " из " + calendarVm.selectedTaskTotal
                            color: Theme.textSecondary
                            font.pixelSize: Theme.fontCaption
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: 5
                            color: Theme.ringTrack
                            radius: 3
                            Rectangle {
                                radius: parent.radius
                                height: parent.height
                                width: calendarVm.selectedTaskTotal
                                      ? parent.width * calendarVm.selectedCompletedCount
                                        / calendarVm.selectedTaskTotal : 0
                                color: Theme.success
                            }
                        }
                    }
                }

                UndatedTaskPanel {
                    id: undatedWide
                    objectName: "calendarUndatedWidePanel"
                    visible: !page.inspecting
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    tasks: calendarVm.undatedTasks
                    selectedUid: calendarVm.selectedUid
                    selectedUids: page.selectedUids
                    actionsEnabled: !calendarVm.busy
                    persistent: true
                    onTaskSelectionRequested: (uid, ctrl, shift) =>
                        page.selectUndatedTask(uid, ctrl, shift)
                    onDragStarted: (uid, sourceKind) => calendarVm.beginDrag(uid, sourceKind)
                    onDragPointer: (uid, x, y, shift) =>
                        page.routeUndatedPointer(undatedWide, x, y, shift)
                    onDragFinished: calendarVm.commitDrop()
                    onDragCanceled: calendarVm.cancelDrag()
                }
            }
        }
    }

    Drawer {
        id: undatedDrawer
        edge: page.compact ? Qt.BottomEdge : Qt.RightEdge
        width: page.compact ? page.width : Math.min(320, page.width - 40)
        height: page.compact ? Math.min(430, page.height * 0.58) : page.height
        interactive: false
        background: Rectangle {
            color: Theme.surface
            border.color: Theme.border
            border.width: 1
        }
        UndatedTaskPanel {
            id: undatedDrawerPanel
            anchors.fill: parent
            anchors.margins: Theme.spacingSm
            tasks: calendarVm.undatedTasks
            selectedUid: calendarVm.selectedUid
            selectedUids: calendarVm.selectedUids
            actionsEnabled: !calendarVm.busy
            onTaskSelectionRequested: (uid, ctrl, shift) =>
                page.selectUndatedTask(uid, ctrl, shift)
            onDragStarted: (uid, sourceKind) => calendarVm.beginDrag(uid, sourceKind)
            onDragPointer: (uid, x, y, shift) =>
                page.routeUndatedPointer(undatedDrawerPanel, x, y, shift)
            onDragFinished: {
                if (calendarVm.commitDrop())
                    undatedDrawer.close()
            }
            onDragCanceled: calendarVm.cancelDrag()
        }
    }

    Drawer {
        id: inspectorDrawer
        edge: Qt.RightEdge
        width: page.compact ? Math.min(page.width - 40, 360) : 360
        height: page.height
        interactive: visible

        onClosed: {
            if (!page.wide && !editorDialog.visible && !confirmDeleteDialog.visible)
                calendarVm.clearSelection()
        }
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
            busy: calendarVm.busy
            snoozeActions: page.selTask
                           ? calendarVm.snoozeActionsFor(page.selTask.uid) : []
            taskPresets: page.selTask
                         ? calendarVm.taskPresetsFor(page.selTask.uid) : []
            elevationOpacity: 0
            borderWidth: 0
            onTagsRequested: uid => page.editTags(uid)
            onEditRequested: uid => page.editEvent(uid)
            onTrackOverdueRequested: (uid, value) => calendarVm.setTrackOverdue(uid, value)
            onToggleRequested: uid => calendarVm.toggleCompleted(uid)
            onDeleteRequested: uid => {
                inspectorDrawer.close()
                confirmDeleteDialog.openFor(uid)
            }
            onDuplicateRequested: uid => calendarVm.duplicateTask(uid)
            onPostponeRequested: (uid, action) => calendarVm.postponeTask(uid, action)
            seriesSummary: page.selTask && page.selTask.isSeriesOccurrence
                           ? calendarVm.seriesSummaryFor(page.selTask.uid) : ""
            onDuplicateSeriesRequested: seriesUid => calendarVm.duplicateSeries(seriesUid)
            onPresetRequested: (uid, presetId) => calendarVm.applyTaskPreset(uid, presetId)
            onPickRequested: uid => page.editEvent(uid)
            onCloseRequested: {
                inspectorDrawer.close()
                calendarVm.clearSelection()
            }
        }
    }

    SnoozeMenu {
        id: snoozeMenu
        vm: calendarVm
        onPickRequested: uid => page.editEvent(uid)
        onClosed: if (!editorDialog.visible) page.restoreFocus()
    }

    ConfirmDialog {
        id: occurrenceMoveConfirm
        objectName: "occurrenceMoveConfirm"
        property bool accepted: false
        headerText: "\u0418\u0437\u043c\u0435\u043d\u0438\u0442\u044c \u0442\u043e\u043b\u044c\u043a\u043e \u044d\u0442\u043e\u0442 \u044d\u043a\u0437\u0435\u043c\u043f\u043b\u044f\u0440"
        message: "\u041c\u0430\u0441\u0442\u0435\u0440 \u0441\u0435\u0440\u0438\u0438 \u043d\u0435 \u0438\u0437\u043c\u0435\u043d\u0438\u0442\u0441\u044f. \u041e\u0431\u043d\u043e\u0432\u043b\u0435\u043d\u0438\u0435 \u043e\u0434\u043d\u043e\u0433\u043e \u044d\u043a\u0437\u0435\u043c\u043f\u043b\u044f\u0440\u0430 \u0431\u0443\u0434\u0435\u0442 \u043e\u0442\u043f\u0440\u0430\u0432\u043b\u0435\u043d\u043e \u0442\u043e\u043b\u044c\u043a\u043e \u043f\u0440\u0438 \u0441\u043b\u0435\u0434\u0443\u044e\u0449\u0435\u0439 \u0440\u0443\u0447\u043d\u043e\u0439 \u0441\u0438\u043d\u0445\u0440\u043e\u043d\u0438\u0437\u0430\u0446\u0438\u0438."
        confirmText: "\u0418\u0437\u043c\u0435\u043d\u0438\u0442\u044c \u044d\u043a\u0437\u0435\u043c\u043f\u043b\u044f\u0440"
        onConfirmed: uid => {
            accepted = true
            calendarVm.confirmOccurrenceScheduleChange()
        }
        onClosed: {
            if (!accepted)
                calendarVm.cancelInteraction()
            accepted = false
            page.restoreFocus()
        }
    }

    TaskEditorDialog {
        id: editorDialog
        objectName: "calendarEditorDialog"
        vm: calendarVm
        onDeleteRequested: uid => confirmDeleteDialog.openFor(uid)
        onClosed: {
            page.resetTime()
            if (!confirmDeleteDialog.visible) page.restoreFocus()
        }
    }

    ConfirmDialog {
        id: confirmDeleteDialog
        headerText: "Удалить задачу?"
        message: "Задача будет помечена удалённой; связанное событие будет "
                 + "удалено при следующей синхронизации."
        onConfirmed: uid => calendarVm.deleteTask(uid)
        onClosed: page.restoreFocus()
    }
    ConfirmDialog {
        id: confirmBulkDeleteDialog
        headerText: "Удалить выбранные задачи?"
        message: "Будут удалены только выбранные задачи из плана дня и списка без даты. Связанные события Google будут удалены при следующей синхронизации."
        onConfirmed: calendarVm.bulkDelete()
        onClosed: page.restoreFocus()
    }
}
