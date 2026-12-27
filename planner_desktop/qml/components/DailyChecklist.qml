import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: panel
    signal manageRequested()
    signal addRequested()
    implicitHeight: body.implicitHeight + 28
    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: 14
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Label {
                text: "Регулярные"
                color: Theme.textPrimary
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
            }
            Badge {
                visible: todayVm.dailyTotalCount > 0
                text: todayVm.dailyDoneCount + " / " + todayVm.dailyTotalCount
            }
            Item { Layout.fillWidth: true }
            IconButton {
                objectName: panel.visible ? "manageDaily" : ""
                iconName: "settings"
                tip: "Настроить регулярные задачи"
                onClicked: panel.manageRequested()
            }
        }
        Repeater {
            model: todayVm.dailyTasks
            delegate: AbstractButton {
                id: habit
                objectName: panel.visible ? "regularCheck_" + modelData.uid : ""
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 36
                hoverEnabled: true
                Accessible.name: modelData.title
                Accessible.role: Accessible.CheckBox
                Accessible.checked: modelData.done
                onClicked: todayVm.toggleDaily(modelData.uid)
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle {
                    radius: Theme.radiusSmall
                    color: habit.hovered || habit.visualFocus ? Theme.surfaceHover : "transparent"
                }
                contentItem: RowLayout {
                    spacing: 8
                    AppIcon {
                        name: habit.modelData.done ? "check" : "circle"
                        color: habit.modelData.done ? Theme.success : Theme.textMuted
                        size: 21
                    }
                    Label {
                        Layout.fillWidth: true
                        text: habit.modelData.title
                        textFormat: Text.PlainText
                        font.strikeout: habit.modelData.done
                        color: habit.modelData.done ? Theme.textMuted : Theme.textPrimary
                        font.pixelSize: Theme.fontBody
                        elide: Text.ElideRight
                    }
                    Label {
                        text: habit.modelData.timeLabel || ""
                        color: Theme.textMuted
                        font.pixelSize: 13
                    }
                }
            }
        }
        AppButton {
            visible: todayVm.dailyTotalCount === 0
            objectName: panel.visible ? "addDailyHabit" : ""
            text: "Добавить регулярную задачу"
            variant: "ghost"
            leftPadding: 4
            iconName: "plus"
            onClicked: panel.addRequested()
        }
    }
}
