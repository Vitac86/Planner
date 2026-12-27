import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

Panel {
    id: panel
    objectName: "preferencesPanel"
    property var vm

    implicitHeight: contents.implicitHeight + 2 * inset
    readonly property int inset: width < 660 ? Theme.spacingLg : Theme.spacingXl

    component Description: ColumnLayout {
        property string title
        property string help
        spacing: Theme.spacingXs
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Label {
            text: parent.title
            font.pixelSize: Theme.fontBody
            font.weight: Font.DemiBold
            font.family: Theme.fontFamily
            color: Theme.textPrimary
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }
        Label {
            text: parent.help
            font.pixelSize: Theme.fontCaption + 1
            font.family: Theme.fontFamily
            color: Theme.textSecondary
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }
    }

    component Divider: Rectangle {
        Layout.fillWidth: true
        implicitHeight: 1
        color: Theme.border
    }

    component ValueRow: GridLayout {
        Layout.fillWidth: true
        columns: panel.width < 660 ? 1 : 2
        columnSpacing: Theme.spacingLg
        rowSpacing: Theme.spacingSm
    }

    component Stepper: SpinBox {
        implicitWidth: 160
        implicitHeight: 44
        editable: true
        font.pixelSize: Theme.fontBody
        font.family: Theme.fontFamily
        background: Rectangle {
            radius: Theme.radiusSmall
            color: Theme.surface
            border.color: parent.activeFocus ? Theme.accent : Theme.borderStrong
        }
    }

    ColumnLayout {
        id: contents
        anchors.fill: parent
        anchors.margins: panel.inset
        spacing: panel.width < 660 ? Theme.spacingMd : Theme.spacingLg

        ValueRow {
            Description {
                title: "Стартовая страница"
                help: "Откроется при следующем запуске Planner."
            }
            AppComboBox {
                id: startupChoice
                objectName: "startupPageChoice"
                Layout.fillWidth: true
                Layout.preferredWidth: 300
                Layout.maximumWidth: 300
                implicitHeight: 44
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fontBody
                textRole: "label"
                valueRole: "value"
                model: [
                    {label: "Сегодня", value: "today"},
                    {label: "Календарь", value: "calendar"},
                    {label: "Последнюю открытую страницу", value: "last"}
                ]
                currentIndex: indexForPreference()
                function indexForPreference() {
                    return !panel.vm ? 0 : panel.vm.startupPage === "calendar" ? 1
                                          : panel.vm.startupPage === "last" ? 2 : 0
                }
                Accessible.name: "Стартовая страница"
                onActivated: if (panel.vm) {
                    panel.vm.setStartupPage(currentValue)
                    currentIndex = Qt.binding(indexForPreference)
                }
            }
        }

        Divider {}

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingMd
            Description {
                title: "Прогресс за день"
                help: "Показывать статистику выполнения на странице «Сегодня»."
            }
            Switch {
                id: completionSwitch
                objectName: "completionStatsSwitch"
                Accessible.name: "Показывать статистику выполнения"
                checked: panel.vm ? panel.vm.showCompletionStats : true
                onToggled: if (panel.vm) {
                    panel.vm.setShowCompletionStats(checked)
                    checked = Qt.binding(function() { return panel.vm.showCompletionStats })
                }
            }
        }

        Divider {}

        ValueRow {
            Description {
                title: "Рабочие часы"
                help: "Начало и конец шкалы времени в календаре."
            }
            RowLayout {
                spacing: Theme.spacingSm
                Label {
                    text: "С"
                    color: Theme.textSecondary
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                }
                Stepper {
                    id: startHour
                    objectName: "workStartHourInput"
                    from: 0
                    to: panel.vm ? panel.vm.workEndHour - 1 : 22
                    value: panel.vm ? panel.vm.workStartHour : 6
                    Accessible.name: "Начало рабочего дня, час"
                    onValueModified: if (panel.vm) {
                        panel.vm.setWorkHours(value, panel.vm.workEndHour)
                        value = Qt.binding(function() { return panel.vm.workStartHour })
                    }
                }
                Label {
                    text: "до"
                    color: Theme.textSecondary
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                }
                Stepper {
                    id: endHour
                    objectName: "workEndHourInput"
                    from: panel.vm ? panel.vm.workStartHour + 1 : 7
                    to: 24
                    value: panel.vm ? panel.vm.workEndHour : 23
                    Accessible.name: "Конец рабочего дня, час"
                    onValueModified: if (panel.vm) {
                        panel.vm.setWorkHours(panel.vm.workStartHour, value)
                        value = Qt.binding(function() { return panel.vm.workEndHour })
                    }
                }
            }
        }

        Divider {}

        ValueRow {
            columns: panel.width < 540 ? 1 : 2
            Description {
                title: "Длительность новой задачи"
                help: "Значение по умолчанию для задач со временем."
            }
            RowLayout {
                spacing: Theme.spacingSm
                Stepper {
                    id: defaultDuration
                    objectName: "defaultDurationInput"
                    from: 5
                    to: 1440
                    stepSize: 5
                    value: panel.vm ? panel.vm.defaultDurationMinutes : 60
                    implicitWidth: 176
                    Accessible.name: "Длительность новой задачи, минут"
                    onValueModified: if (panel.vm) {
                        panel.vm.setDefaultDurationMinutes(value)
                        value = Qt.binding(function() { return panel.vm.defaultDurationMinutes })
                    }
                }
                Label {
                    text: "мин"
                    color: Theme.textSecondary
                    font.pixelSize: Theme.fontBody
                    font.family: Theme.fontFamily
                }
            }
        }

        Divider {}

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingSm
            AppIcon { name: "check"; color: Theme.success; size: 17 }
            Label {
                text: "Настройки, размер окна, вид и фильтр календаря сохраняются автоматически."
                font.pixelSize: Theme.fontCaption + 1
                font.family: Theme.fontFamily
                color: Theme.textSecondary
                wrapMode: Text.WordWrap
                Layout.fillWidth: true
            }
        }

        Label {
            objectName: "preferencesError"
            text: panel.vm ? panel.vm.errorMessage : ""
            visible: text.length > 0
            color: Theme.danger
            font.pixelSize: Theme.fontCaption
            font.family: Theme.fontFamily
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            Accessible.role: Accessible.AlertMessage
        }
    }
}
