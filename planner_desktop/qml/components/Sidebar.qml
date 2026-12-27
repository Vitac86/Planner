import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Rectangle {
    id: sidebar
    property int currentIndex: 0
    property bool collapsed: false
    property var timerModel
    signal pageSelected(int index)
    signal syncSettingsRequested()
    signal shortcutsRequested()
    signal focusRequested()

    implicitWidth: collapsed ? 72 : 214
    color: Theme.surface

    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Theme.border
    }

    component NavButton: AbstractButton {
        id: button
        required property string symbol
        property string hint: text
        property string badge: ""
        property bool active: false
        property bool framed: false
        implicitHeight: 42
        Layout.fillWidth: true
        hoverEnabled: true
        Accessible.name: hint
        Accessible.selected: active
        ToolTip.visible: (hovered || visualFocus) && (sidebar.collapsed || hint !== text)
        ToolTip.text: hint
        ToolTip.delay: 400
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        background: Rectangle {
            radius: Theme.radiusSmall
            color: button.active ? Theme.accentSoft
                   : button.hovered ? Theme.surfaceHover
                   : button.framed ? Theme.surfaceMuted : "transparent"
            border.width: button.visualFocus || button.framed ? 1 : 0
            border.color: button.visualFocus ? Theme.accent : Theme.border
            Behavior on color { ColorAnimation { duration: 100 } }
        }
        contentItem: RowLayout {
            spacing: 11
            AppIcon {
                Layout.leftMargin: sidebar.collapsed ? 13 : 12
                size: 19
                name: button.symbol
                color: button.active ? Theme.accent : Theme.textSecondary
            }
            Label {
                visible: !sidebar.collapsed
                text: button.text
                Layout.fillWidth: true
                font.pixelSize: Theme.fontBody
                font.weight: button.active ? Font.DemiBold : Font.Medium
                elide: Text.ElideRight
                color: button.active ? Theme.accent : Theme.textSecondary
            }
            Label {
                Layout.rightMargin: 12
                visible: !sidebar.collapsed && button.badge !== ""
                text: button.badge
                font.pixelSize: Theme.fontCaption
                font.weight: Font.Medium
                color: button.active ? Theme.accent : Theme.textMuted
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.topMargin: 24
        anchors.bottomMargin: Theme.spacingLg
        anchors.leftMargin: sidebar.collapsed ? 13 : 14
        anchors.rightMargin: sidebar.collapsed ? 13 : 14
        spacing: 4

        RowLayout {
            Layout.leftMargin: sidebar.collapsed ? 5 : 9
            Layout.bottomMargin: 22
            spacing: 10
            Rectangle {
                implicitWidth: 36
                implicitHeight: 36
                radius: 11
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.accentGradTop }
                    GradientStop { position: 1; color: Theme.accentGradBottom }
                }
                AppIcon {
                    anchors.centerIn: parent
                    name: "planner"
                    color: Theme.textOnAccent
                    size: 24
                    strokeWidth: 2.6
                }
            }
            Label {
                visible: !sidebar.collapsed
                text: "Planner"
                font.pixelSize: 21
                font.weight: Font.Bold
                font.letterSpacing: -0.6
                color: Theme.textPrimary
            }
        }

        NavButton {
            objectName: "sidebarSearch"
            text: "Поиск"
            symbol: "search"
            badge: "Ctrl+F"
            hint: "Поиск по задачам (Ctrl+F)"
            framed: true
            Layout.bottomMargin: 12
            onClicked: searchVm.openSearch()
        }
        NavButton {
            objectName: "sidebarToday"
            text: "Сегодня"
            symbol: "today"
            badge: todayVm.todayCount > todayVm.completedTodayCount
                   ? String(todayVm.todayCount - todayVm.completedTodayCount) : ""
            active: sidebar.currentIndex === 0
            onClicked: sidebar.pageSelected(0)
        }
        NavButton {
            objectName: "sidebarCalendar"
            text: "Календарь"
            symbol: "calendar"
            active: sidebar.currentIndex === 1
            onClicked: sidebar.pageSelected(1)
        }
        NavButton {
            objectName: "sidebarHistory"
            text: "История"
            symbol: "history"
            active: sidebar.currentIndex === 2
            onClicked: sidebar.pageSelected(2)
        }
        NavButton {
            visible: !!sidebar.timerModel && sidebar.timerModel.started
            text: sidebar.timerModel && sidebar.timerModel.running ? "Фокус" : "Пауза"
            symbol: "timer"
            badge: sidebar.timerModel ? sidebar.timerModel.display : ""
            hint: text + " · " + badge
            active: true
            onClicked: sidebar.focusRequested()
        }
        Item { Layout.fillHeight: true }
        NavButton {
            objectName: "undoLastActionButton"
            visible: undoVm.canUndo
            text: "Отменить"
            symbol: "undo"
            hint: undoVm.actionLabel + " (Ctrl+Z)"
            badge: "Ctrl+Z"
            onClicked: undoVm.undo()
        }
        NavButton {
            objectName: "sidebarHelp"
            text: "Клавиши"
            symbol: "keyboard"
            badge: "F1"
            hint: "Сочетания клавиш (F1)"
            onClicked: sidebar.shortcutsRequested()
        }
        NavButton {
            objectName: "sidebarSettings"
            text: "Настройки"
            symbol: "settings"
            active: sidebar.currentIndex === 3
            onClicked: sidebar.pageSelected(3)
        }

        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border; Layout.topMargin: 6 }
        AbstractButton {
            id: sync
            objectName: "sidebarSync"
            Layout.fillWidth: true
            implicitHeight: sidebar.collapsed ? 42 : syncRow.implicitHeight + 20
            hoverEnabled: true
            Accessible.name: settingsVm.syncStatusText + ". Открыть настройки синхронизации"
            ToolTip.visible: hovered || visualFocus
            ToolTip.text: Accessible.name
            ToolTip.delay: 400
            onClicked: sidebar.syncSettingsRequested()
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            background: Rectangle {
                radius: Theme.radiusSmall
                color: sync.hovered ? Theme.surfaceHover : "transparent"
                border.width: sync.visualFocus ? 1 : 0
                border.color: Theme.accent
            }
            contentItem: RowLayout {
                id: syncRow
                spacing: Theme.spacingSm
                AppIcon {
                    Layout.leftMargin: 13
                    size: 19
                    name: settingsVm.hasSyncQueue ? "refresh" : "info"
                    color: settingsVm.lastSyncError ? Theme.danger :
                           settingsVm.googleConnected ? Theme.success : Theme.textMuted
                }
                Label {
                    visible: !sidebar.collapsed
                    Layout.fillWidth: true
                    Layout.rightMargin: 4
                    text: settingsVm.syncStatusText
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                    font.pixelSize: Theme.fontCaption
                    color: Theme.textMuted
                    lineHeight: 1.15
                }
            }
        }
    }
}
