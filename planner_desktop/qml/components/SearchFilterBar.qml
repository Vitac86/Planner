import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

ColumnLayout {
    id: bar
    property var vm: null
    property bool compact: false
    spacing: Theme.spacingSm
    readonly property bool popupOpen: scopeCombo.popup.visible || priorityCombo.popup.visible || kindCombo.popup.visible || tagCombo.popup.visible

    SegmentedControl {
        Layout.fillWidth: true
        current: bar.vm ? bar.vm.statusFilter : "all"
        options: [
            { label: "Активные", value: "active" },
            { label: "Выполненные", value: "completed" },
            { label: "Все", value: "all" }
        ]
        Accessible.name: "Фильтр состояния задач"
        onSelected: value => bar.vm.setStatusFilter(value)
    }
    component Filter: AppComboBox {
        id: filter
        Layout.fillWidth: true
        Layout.preferredWidth: 180
        Layout.minimumWidth: 0
        font.pixelSize: 13
        implicitHeight: 38
        leftPadding: 12
        rightPadding: 28
        background: Rectangle {
            radius: Theme.radiusSmall
            color: filter.hovered ? Theme.surfaceHover : Theme.surface
            border.color: filter.activeFocus || filter.currentIndex > 0 ? Theme.accent : Theme.borderStrong
        }

    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spacingSm
        Filter {
            id: scopeCombo
            model: [
                { text: "Любое расписание", value: "all" },
                { text: "Сегодня", value: "today" },
                { text: "На этой неделе", value: "this_week" },
                { text: "Запланированные", value: "scheduled" },
                { text: "Без даты", value: "undated" },
                { text: "На весь день", value: "all_day" }
            ]
            textRole: "text"
            currentIndex: {
                var values = ["all", "today", "this_week", "scheduled", "undated", "all_day"]
                return Math.max(0, values.indexOf(bar.vm ? bar.vm.scopeFilter : "all"))
            }
            displayText: bar.compact && currentIndex === 0 ? "Расписание" : currentText
            Accessible.name: "Фильтр расписания"
            onActivated: bar.vm.setScopeFilter(model[currentIndex].value)
        }
        Filter {
            id: priorityCombo
            model: ["Любой приоритет", "Без приоритета", "Низкий", "Средний", "Высокий"]
            currentIndex: bar.vm ? bar.vm.priorityFilter + 1 : 0
            displayText: bar.compact && currentIndex === 0 ? "Приоритет" : currentText
            Accessible.name: "Фильтр приоритета"
            onActivated: bar.vm.setPriorityFilter(currentIndex - 1)
        }
        Filter {
            id: kindCombo
            model: [
                { text: "Любой вид", value: "all" },
                { text: "Обычные", value: "ordinary" },
                { text: "Локальные серии", value: "local_series" },
                { text: "Серии Google", value: "google_series" }
            ]
            textRole: "text"
            currentIndex: {
                var values = ["all", "ordinary", "local_series", "google_series"]
                return Math.max(0, values.indexOf(bar.vm ? bar.vm.kindFilter : "all"))
            }
            Accessible.name: "Фильтр вида задачи"
            onActivated: bar.vm.setKindFilter(model[currentIndex].value)
        }
        Filter {
            id: tagCombo
            objectName: "searchTagPicker"
            visible: count > 0
            Layout.preferredWidth: 148
            model: bar.vm ? bar.vm.availableTags : []
            textRole: "name"
            currentIndex: -1
            displayText: "Теги" + (bar.vm && bar.vm.tagFilters.length ? " · " + bar.vm.tagFilters.length : "")
            Accessible.name: "Отобрать задачи по тегам"
            onActivated: index => {
                const tag = model[index]
                if (tag) bar.vm.toggleTagFilter(tag.name)
                currentIndex = -1
            }
        }
        AppButton {
            visible: bar.vm && bar.vm.activeFilterCount > 0
            text: bar.compact ? "" : "Сбросить"
            ToolTip.text: "Сбросить фильтры"
            ToolTip.visible: hovered
            iconName: "refresh"
            variant: "ghost"
            Accessible.name: "Сбросить все фильтры поиска"
            onClicked: bar.vm.clearFilters()
        }
    }
}
