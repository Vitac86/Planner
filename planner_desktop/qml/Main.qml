import QtQuick
import QtQuick.Window
import QtQuick.Controls
import QtQuick.Controls.Material
import QtQuick.Layouts
import QtQuick.Effects

import "components"
import "pages"
import "theme"

ApplicationWindow {
    id: root
    visible: true
    width: 1240
    height: 800
    // Минимальный работоспособный размер задаёт Python (domain/layout.py).
    minimumWidth: uiVm.minWindowWidth
    minimumHeight: uiVm.minWindowHeight
    title: sessionTimer.started ? sessionTimer.display + " · Planner" : "Planner"

    Material.theme: Material.Light
    Material.accent: Theme.accent
    Material.primary: Theme.accent
    color: Theme.background
    font.family: Theme.fontFamily

    property int currentPage: 0
    property bool preferencesReady: false
    Component.onCompleted: {
        width = Math.max(minimumWidth, Math.min(prefsVm.windowWidth, Screen.desktopAvailableWidth))
        height = Math.max(minimumHeight, Math.min(prefsVm.windowHeight, Screen.desktopAvailableHeight))
        currentPage = prefsVm.startupPageIndex
        preferencesReady = true
    }
    onCurrentPageChanged: if (preferencesReady) prefsVm.rememberPage(currentPage)
    onWidthChanged: if (preferencesReady) windowSizeTimer.restart()
    onHeightChanged: if (preferencesReady) windowSizeTimer.restart()
    onClosing: {
        rememberWindowSize()
        draftsVm.flush()
    }
    function rememberWindowSize() {
        if (preferencesReady && visibility === Window.Windowed)
            prefsVm.rememberWindowSize(width, height)
    }
    Timer {
        id: windowSizeTimer
        interval: 500
        onTriggered: root.rememberWindowSize()
    }

    // ---- маршрутизация сокращений ----
    // Политика в Python (domain/keyboard.py через uiVm.allowShortcut):
    // «голые» клавиши уступают текстовому вводу и открытым диалогам.
    function _typingNow() {
        var it = root.activeFocusItem
        return !!(it && (it instanceof TextInput || it instanceof TextEdit))
    }
    readonly property bool anyDialogOpen:
        todayPage.dialogsOpen || calendarPage.dialogsOpen || historyPage.dialogsOpen
        || settingsPage.dialogsOpen || globalSearch.blocksWindow || syncErrorEditor.visible
        || syncErrorDeleteDialog.visible || shortcuts.visible
    Popup {
        id: updating
        parent: Overlay.overlay
        anchors.centerIn: parent
        visible: typeof updateVm !== "undefined" && !!updateVm && updateVm.installing
        modal: true
        focus: true
        closePolicy: Popup.NoAutoClose
        padding: 24
        width: Math.min(420, root.width - 48)
        contentItem: ColumnLayout {
            spacing: 16
            Label {
                Layout.fillWidth: true
                text: updating.visible ? updateVm.message : ""
                color: Theme.textPrimary
                wrapMode: Text.WordWrap
            }
            ProgressBar { Layout.fillWidth: true; indeterminate: updating.visible }
        }
    }
    function _allow(name) {
        if (updating.visible) return false
        return uiVm.allowShortcut(name, root._typingNow(), root.anyDialogOpen)
    }
    function _newTaskOnCurrentPage() {
        if (root.currentPage === 1) calendarPage.newTask()
        else { root.currentPage = 0; todayPage.newTask() }
    }
    function _newScheduledTaskOnCurrentPage() {
        if (root.currentPage === 1) calendarPage.newScheduledTask()
        else { root.currentPage = 0; todayPage.newScheduledTask() }
    }
    function _newTaskFromTemplateOnCurrentPage() {
        if (root.currentPage === 1) calendarPage.newTaskFromTemplate()
        else { root.currentPage = 0; todayPage.newTaskFromTemplate() }
    }
    function _currentTaskPage() {
        if (root.currentPage === 0) return todayPage
        if (root.currentPage === 1) return calendarPage
        if (root.currentPage === 2) return historyPage
        return null
    }
    function _duplicateSelectedOnCurrentPage() {
        var page = root._currentTaskPage()
        if (page) page.duplicateSelected()
    }

    Item {
        id: shortcutScope
        anchors.fill: parent
        focus: true

        // «Голые» клавиши обрабатываются по цепочке фокуса: если Enter/Space/
        // Delete съело текстовое поле или кнопка — сюда они не долетят,
        // поэтому набор текста сокращения не ломают. Политика Python
        // проверяется дополнительно (диалоги, зарезервированные клавиши).
        Keys.onPressed: event => {
            var page = root._currentTaskPage()
            if (event.key === Qt.Key_Escape) {
                if (root.currentPage === 1 && calendarPage.cancelInteraction()) {
                    event.accepted = true
                } else if (page && root._allow("clear_selection")) {
                    page.clearSelection()
                    event.accepted = true
                }
            } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                if (page && root._allow("open_selected")) {
                    page.openSelected()
                    event.accepted = true
                }
            } else if (event.key === Qt.Key_Space) {
                if (page && root._allow("toggle_selected")) {
                    page.toggleSelected()
                    event.accepted = true
                }
            } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
                if (page && root._allow("delete_selected")) {
                    page.deleteSelected()
                    event.accepted = true
                }
            }
        }

        RowLayout {
            anchors.fill: parent
            spacing: 0

            Sidebar {
                Layout.fillHeight: true
                collapsed: root.width < 1180
                Layout.preferredWidth: implicitWidth
                timerModel: sessionTimer
                currentIndex: root.currentPage
                onShortcutsRequested: shortcuts.open()
                onFocusRequested: {
                    root.currentPage = 0
                    todayPage.revealTimer()
                }
                onPageSelected: index => root.currentPage = index
                onSyncSettingsRequested: {
                    root.currentPage = 3
                    Qt.callLater(settingsPage.scrollToSync)
                }
            }

            // Область контента с мягким вертикальным градиентом фона.
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        GradientStop { position: 0.0; color: Theme.background }
                        GradientStop { position: 1.0; color: Theme.backgroundAlt }
                    }
                }

                StackLayout {
                    anchors.fill: parent
                    currentIndex: root.currentPage

                    TodayPage { id: todayPage; objectName: "todayPage"; session: sessionTimer }
                    CalendarPage { id: calendarPage; objectName: "calendarPage" }
                    HistoryPage { id: historyPage; objectName: "historyPage" }
                    SettingsPage { id: settingsPage }
                }
            }
        }
    }

    FocusTimer {
        id: sessionTimer
        objectName: "focusTimer"
        onFinished: {
            toast.show("Время вышло. Пора сделать перерыв")
            root.alert(5000)
        }
    }
    ShortcutsDialog { id: shortcuts; objectName: "shortcutsDialog" }
    Shortcut {
        sequence: "F1"
        enabled: !root.anyDialogOpen
        onActivated: shortcuts.open()
    }
    Shortcut { sequence: "Ctrl+1"; enabled: !root.anyDialogOpen; onActivated: root.currentPage = 0 }
    Shortcut { sequence: "Ctrl+2"; enabled: !root.anyDialogOpen; onActivated: root.currentPage = 1 }
    Shortcut { sequence: "Ctrl+3"; enabled: !root.anyDialogOpen; onActivated: root.currentPage = 2 }
    Shortcut { sequence: "Ctrl+4"; enabled: !root.anyDialogOpen; onActivated: root.currentPage = 3 }

    // ---- клавиатурные сокращения окна (см. docs/SHORTCUTS.md) ----
    Shortcut {
        sequence: "Ctrl+N"
        enabled: root._allow("new_task")
        onActivated: root._newTaskOnCurrentPage()
    }
    Shortcut {
        sequence: "Ctrl+Shift+N"
        enabled: root._allow("new_scheduled_task")
        onActivated: root._newScheduledTaskOnCurrentPage()
    }
    // Ctrl+Alt+N — новая задача из шаблона (Phase 3.2A).
    Shortcut {
        sequence: "Ctrl+Alt+N"
        enabled: root._allow("new_from_template")
        onActivated: root._newTaskFromTemplateOnCurrentPage()
    }
    Shortcut {
        sequences: ["Ctrl+K", "Meta+K"]
        enabled: root._allow("quick_add")
        onActivated: { root.currentPage = 0; todayPage.focusQuickAdd() }
    }
    Shortcut {
        sequence: "/"
        enabled: root._allow("quick_add_slash")
        onActivated: { root.currentPage = 0; todayPage.focusQuickAdd() }
    }
    // Ctrl+R — перечитать ТОЛЬКО локальные модели; Google-синк не запускается.
    Shortcut {
        sequence: "Ctrl+R"
        enabled: root._allow("refresh")
        onActivated: {
            todayVm.refresh()
            calendarVm.refresh()
            historyVm.refresh()
            dailyVm.refresh()
            settingsVm.refresh()
            toast.show("Данные обновлены")
        }
    }
    Shortcut {
        sequences: ["Ctrl+F", "Meta+F"]
        // Ctrl+F while already open must refocus the field, so it bypasses the
        // overlay's dialog guard while retaining the typing-safe Ctrl policy.
        enabled: !globalSearch.childDialogOpen && (globalSearch.visible || root._allow("search"))
        onActivated: searchVm.openSearch()
    }
    Shortcut {
        sequence: "Ctrl+D"
        enabled: !globalSearch.visible && root._allow("duplicate_selected")
        onActivated: root._duplicateSelectedOnCurrentPage()
    }
    Shortcut {
        sequences: [StandardKey.Undo]
        // Text inputs keep their own undo history, including Quick Add drafts.
        enabled: undoVm.canUndo && !root._typingNow() && !root.anyDialogOpen
        onActivated: undoVm.undo()
    }

    // Навигация по дням недели на «Календаре» стрелками (вне текстовых полей).
    Shortcut {
        sequence: "Left"
        enabled: root.currentPage === 1 && root._allow("calendar_prev_day")
        onActivated: calendarPage.selectPrevDay()
    }
    Shortcut {
        sequence: "Right"
        enabled: root.currentPage === 1 && root._allow("calendar_next_day")
        onActivated: calendarPage.selectNextDay()
    }
    Shortcut {
        sequence: "PgUp"
        enabled: root.currentPage === 1 && root._allow("calendar_prev_period")
        onActivated: calendarPage.selectPrevPeriod()
    }
    Shortcut {
        sequence: "PgDown"
        enabled: root.currentPage === 1 && root._allow("calendar_next_period")
        onActivated: calendarPage.selectNextPeriod()
    }
    Shortcut {
        sequence: "Home"
        enabled: root.currentPage === 1 && calendarPage.gridFocused
                 && root._allow("calendar_today")
        onActivated: calendarPage.goToToday()
    }
    Shortcut {
        sequence: "Up"
        enabled: root.currentPage === 1 && calendarPage.gridFocused
                 && root._allow("calendar_prev_event")
        onActivated: calendarPage.selectPrevEvent()
    }
    Shortcut {
        sequence: "Down"
        enabled: root.currentPage === 1 && calendarPage.gridFocused
                 && root._allow("calendar_next_event")
        onActivated: calendarPage.selectNextEvent()
    }
    Shortcut {
        sequence: "Alt+Up"
        enabled: root.currentPage === 1 && root._allow("calendar_move_slot")
        onActivated: calendarPage.moveSelectedMinutes(-15)
    }
    Shortcut {
        sequence: "Alt+Down"
        enabled: root.currentPage === 1 && root._allow("calendar_move_slot")
        onActivated: calendarPage.moveSelectedMinutes(15)
    }
    Shortcut {
        sequence: "Alt+Shift+Left"
        enabled: root.currentPage === 1 && root._allow("calendar_move_day")
        onActivated: calendarPage.moveSelectedDays(-1)
    }
    Shortcut {
        sequence: "Alt+Shift+Right"
        enabled: root.currentPage === 1 && root._allow("calendar_move_day")
        onActivated: calendarPage.moveSelectedDays(1)
    }
    Shortcut {
        sequence: "Alt+Shift+Up"
        enabled: root.currentPage === 1 && root._allow("calendar_resize")
        onActivated: calendarPage.resizeSelectedMinutes(-15)
    }
    Shortcut {
        sequence: "Alt+Shift+Down"
        enabled: root.currentPage === 1 && root._allow("calendar_resize")
        onActivated: calendarPage.resizeSelectedMinutes(15)
    }
    Shortcut {
        sequence: "Ctrl+Alt+A"
        enabled: root.currentPage === 1 && root._allow("calendar_to_all_day")
        onActivated: calendarPage.convertSelectedToAllDay()
    }
    Shortcut {
        sequence: "Ctrl+Alt+U"
        enabled: root.currentPage === 1 && root._allow("calendar_unschedule")
        onActivated: calendarPage.unscheduleSelected()
    }

    // ---- всплывашки успеха/ошибки ----
    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        onActionTriggered: undoVm.undo()
    }

    Connections {
        target: undoVm
        function onActionRecorded(label) { toast.queueAction(label, "Отменить") }
        function onToastMessage(text) { toast.show(text) }
        function onToastError(text) { toast.showError(text) }
    }
    Connections {
        target: prefsVm
        function onToastError(text) { toast.showError(text) }
    }
    Connections {
        target: syncErrorsVm
        function onToastMessage(text) { toast.show(text) }
        function onOpenTaskRequested(uid) { syncErrorEditor.openForEdit(uid) }
    }
    TaskEditorDialog {
        id: syncErrorEditor
        objectName: "syncErrorTaskEditor"
        vm: todayVm
        onDeleteRequested: uid => syncErrorDeleteDialog.openFor(uid)
    }
    ConfirmDialog {
        id: syncErrorDeleteDialog
        objectName: "syncErrorDeleteDialog"
        headerText: "Удалить задачу?"
        message: "Задача будет удалена. Связанное событие Google будет удалено при синхронизации."
        onConfirmed: uid => todayVm.deleteTask(uid)
    }

    Connections {
        target: todayVm
        function onToastMessage(text) { toast.show(text) }
        function onToastError(text) { toast.showError(text) }
    }
    Connections {
        target: calendarVm
        function onToastMessage(text) { toast.show(text) }
        function onToastError(text) { toast.showError(text) }
    }
    Connections {
        target: historyVm
        function onToastMessage(text) { toast.show(text) }
        function onToastError(text) { toast.showError(text) }
    }
    Connections {
        target: dailyVm
        function onToastMessage(text) { toast.show(text) }
    }
    Connections {
        target: settingsVm
        function onToastMessage(text) { toast.show(text) }
    }
    Connections {
        target: searchVm
        function onToastMessage(text) { toast.show(text) }
        function onToastError(text) { toast.showError(text) }
    }

    GlobalSearch {
        id: globalSearch
        vm: searchVm
    }
}
