import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

Panel {
    id: summary
    property bool showStats: true
    signal editRequested(string uid)
    readonly property int total: todayVm.todayCount
    readonly property int done: todayVm.completedTodayCount
    readonly property var rows: todayVm.todayTasks
    property string now: Qt.formatTime(new Date(), "hh:mm")
    // An earlier unfinished meeting should not eclipse the next appointment.
    readonly property var next: rows.find(t => !t.completed && !t.isAllDay && !t.fromPreviousDay
                                               && t.timeLabel.slice(0, 5) >= now)
    visible: showStats || !!next
    implicitHeight: body.implicitHeight + 36
    Timer {
        running: summary.visible
        repeat: true
        interval: 15000
        onTriggered: summary.now = Qt.formatTime(new Date(), "hh:mm")
    }
    onVisibleChanged: if (visible) now = Qt.formatTime(new Date(), "hh:mm")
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
                    text: (summary.total ? Math.round(100 * summary.done / summary.total) : 0) + "%"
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
                    color: Theme.textPrimary
                    font.pixelSize: Theme.fontSubtitle
                    font.weight: Font.DemiBold
                }
                Label {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: !summary.total ? "Пока нет задач" :
                          summary.done === summary.total ? "Всё выполнено" :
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
            onClicked: if (summary.next) summary.editRequested(summary.next.uid)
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
