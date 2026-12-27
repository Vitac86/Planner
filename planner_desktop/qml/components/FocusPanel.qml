import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: panel
    required property var session
    implicitHeight: body.implicitHeight + 32
    color: Theme.accentSoft
    borderColor: Theme.accentSoftBorder

    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: Theme.spacingLg
        spacing: 10
        RowLayout {
            spacing: Theme.spacingSm
            AppIcon { name: "timer"; color: Theme.accent; size: 18 }
            Label {
                text: "Фокус"
                ToolTip.visible: focusHelp.hovered
                ToolTip.text: "Таймер для работы без отвлечений. В конце появится напоминание о перерыве. Задачу отметьте вручную."
                HoverHandler { id: focusHelp }
                color: Theme.textPrimary
                font.pixelSize: Theme.fontSubtitle
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
            Repeater {
                model: [15, 25, 45]
                delegate: AbstractButton {
                    required property int modelData
                    visible: !panel.session.started
                    implicitWidth: 34
                    implicitHeight: 26
                    hoverEnabled: true
                    Accessible.name: modelData + " минут"
                    Accessible.checked: panel.session.minutes === modelData
                    onClicked: panel.session.setMinutes(modelData)
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    background: Rectangle {
                        color: parent.Accessible.checked || parent.hovered ? Theme.surface : "transparent"
                        radius: 7
                        border.color: parent.visualFocus ? Theme.accent : "transparent"
                    }
                    contentItem: Label {
                        text: parent.modelData
                        color: parent.Accessible.checked ? Theme.accent : Theme.textSecondary
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                }
            }
            IconButton {
                visible: panel.session.started
                iconName: "close"
                tip: "Сбросить таймер"
                onClicked: panel.session.reset()
            }
        }
        Label {
            visible: panel.session.taskTitle.length > 0
            text: panel.session.taskTitle
            textFormat: Text.PlainText
            font.pixelSize: Theme.fontBody
            color: Theme.textSecondary
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        RowLayout {
            Label {
                objectName: "focusDisplay"
                text: panel.session.display
                color: Theme.textPrimary
                font.pixelSize: 30
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
            AppButton {
                objectName: "focusToggle"
                iconName: panel.session.running ? "pause" : "play"
                text: panel.session.running ? "Пауза" : (panel.session.started ? "Продолжить" : "Начать")
                variant: "primary"
                onClicked: panel.session.running ? panel.session.pause() : panel.session.start("")
            }
        }
    }
}
