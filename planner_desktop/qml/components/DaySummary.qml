import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: summary
    property bool showStats: true
    signal editRequested(string uid)
    signal regularRequested(string uid)
    readonly property var progress: todayVm.dayProgress
    readonly property int total: progress.total
    readonly property int done: progress.done
    property string now: Qt.formatTime(new Date(), "hh:mm")
    readonly property var next: {
        const tasks = todayVm.todayTasks.filter(t => !t.completed && !t.isAllDay && !t.fromPreviousDay)
        const regular = todayVm.dailyTasks.filter(t => !t.done && t.timeLabel)
            .map(t => ({ uid: t.uid, title: t.title, timeLabel: t.timeLabel.padStart(5, "0"), regular: true }))
        return tasks.concat(regular).filter(t => t.timeLabel.slice(0, 5) >= now)
            .sort((a, b) => a.timeLabel.slice(0, 5).localeCompare(b.timeLabel.slice(0, 5)))[0]
    }
    visible: showStats || !!next
    implicitHeight: body.implicitHeight + 36
    Timer {
        running: true
        repeat: true
        interval: 15000
        onTriggered: summary.now = Qt.formatTime(new Date(), "hh:mm")
    }
    readonly property string planDate: todayVm.todayIso
    onPlanDateChanged: now = Qt.formatTime(new Date(), "hh:mm")
    ColumnLayout {
        id: body
        anchors.fill: parent
        anchors.margins: 18
        spacing: 14
        RowLayout {
            Layout.fillWidth: true
            visible: summary.showStats
            spacing: Theme.spacingLg
            ProgressRing {
                Layout.preferredWidth: 76
                Layout.preferredHeight: 76
                thickness: 7
                value: summary.done
                total: summary.total
                barColor: summary.total > 0 && summary.done === summary.total ? Theme.success : Theme.accent
                Label {
                    anchors.centerIn: parent
                    objectName: "dayProgressPercent"
                    text: summary.progress.percent + "%"
                    color: Theme.textPrimary
                    font.pixelSize: 18
                    font.weight: Font.DemiBold
                }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 5
                Label {
                    text: "Прогресс дня"
                    ToolTip.visible: progressHover.hovered
                    ToolTip.text: "Задачи на сегодня и регулярные дела этого дня. Задачи без даты и просроченные не входят."
                    HoverHandler { id: progressHover }
                    color: Theme.textPrimary
                    font.pixelSize: Theme.fontSubtitle
                    font.weight: Font.DemiBold
                }
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    objectName: "dayProgressCaption"
                    text: !summary.total ? "Пока нет задач" :
                          "Выполнено " + summary.done + " из " + summary.total
                    color: summary.total && summary.total === summary.done ? Theme.success : Theme.textSecondary
                    font.pixelSize: 13
                }
            }
        }
        Rectangle {
            visible: !!summary.next && summary.showStats
            Layout.fillWidth: true
            implicitHeight: 1
            color: Theme.border
        }
        AbstractButton {
            visible: !!summary.next
            Layout.fillWidth: true
            hoverEnabled: true
            Accessible.name: "Ближайшая задача. " + (summary.next ? summary.next.title : "")
            onClicked: {
                if (!summary.next) return
                if (summary.next.regular) summary.regularRequested(summary.next.uid)
                else summary.editRequested(summary.next.uid)
            }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            background: Rectangle {
                color: parent.hovered || parent.visualFocus ? Theme.accentSoft : "transparent"
                radius: Theme.radiusSmall
            }
            contentItem: ColumnLayout {
                spacing: 5
                RowLayout {
                    AppIcon { name: "clock"; size: 15; color: Theme.accent }
                    Label {
                        color: Theme.accent
                        text: "Дальше  ·  " + (summary.next ? summary.next.timeLabel : "")
                        font.pixelSize: 13
                    }
                }
                Label {
                    text: summary.next ? summary.next.title : ""
                    textFormat: Text.PlainText
                    color: Theme.textPrimary
                    font.pixelSize: Theme.fontBody
                    font.weight: Font.DemiBold
                    elide: Text.ElideRight
                    Layout.fillWidth: true
                }
            }
        }
    }
}
