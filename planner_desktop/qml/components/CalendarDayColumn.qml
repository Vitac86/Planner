import QtQuick

import "../theme"

// One timed day column. Geometry ratios and overlap columns are ViewModel data.
Item {
    id: column

    property var dayData: ({ timedEvents: [] })
    property var currentTimeData: ({ visible: false, dayIndex: -1 })
    property string selectedUid: ""
    property int visibleStartHour: 6
    property int visibleEndHour: 23
    property real hourHeight: 64
    property bool actionsEnabled: true
    property int selectedMinute: -1

    signal eventSelected(string uid)
    signal eventEditRequested(string uid)
    signal dailyRequested(string uid, string dateText)
    signal dragStarted(string uid, string sourceKind)
    signal dragPointer(string uid, real x, real y, bool shift)
    signal dragFinished()
    signal dragCanceled()
    signal resizeStarted(string uid, string edge)
    signal resizePointer(string dateText, real y, real height, bool shift)
    signal resizeFinished()
    signal resizeCanceled()

    readonly property real gridHeight: (visibleEndHour - visibleStartHour) * hourHeight
    height: gridHeight

    Rectangle {
        anchors.fill: parent
        color: column.dayData.isSelected ? Theme.accentSoft : Theme.surface
        opacity: column.dayData.isSelected ? 0.42 : 0.92
    }

    // Full-hour and half-hour rules.
    Repeater {
        model: (column.visibleEndHour - column.visibleStartHour) * 2 + 1
        delegate: Rectangle {
            required property int index
            x: 0
            y: index * column.hourHeight / 2
            width: column.width
            height: 1
            color: index % 2 === 0 ? Theme.borderStrong : Theme.border
            opacity: index % 2 === 0 ? 0.9 : 0.55
        }
    }
    Rectangle {
        anchors.right: parent.right
        width: 1
        height: parent.height
        color: Theme.borderStrong
    }

    Rectangle {
        visible: column.selectedMinute >= 0
        x: 3
        y: (column.selectedMinute / 60 - column.visibleStartHour) * column.hourHeight
        width: column.width - 6
        height: column.hourHeight / 4
        radius: 4
        color: Theme.accentSoftHover
        border.color: Theme.accent
        border.width: 1
    }

    Repeater {
        model: column.dayData.timedEvents || []
        delegate: CalendarEventBlock {
            id: eventBlock
            required property var modelData

            eventData: modelData
            selected: column.selectedUid === modelData.uid
            actionsEnabled: column.actionsEnabled
            readonly property real eventGap: 3
            readonly property int providedColumns: Math.max(1, modelData.overlapColumnCount)
            readonly property real slotWidth:
                (column.width - eventGap * (providedColumns + 1)) / providedColumns
            x: eventGap + modelData.overlapColumnIndex * (slotWidth + eventGap)
            y: modelData.topRatio * column.gridHeight + 1
            width: Math.max(22, slotWidth)
            height: Math.max(18, modelData.heightRatio * column.gridHeight - 2)
            z: selected || activeFocus ? 5 : 3
            onSelectedRequested: uid => column.eventSelected(uid)
            onEditRequested: uid => column.eventEditRequested(uid)
            onDailyRequested: (uid, dateText) => column.dailyRequested(uid, dateText)
            onDragStarted: (uid, sourceKind) => column.dragStarted(uid, sourceKind)
            onDragMoved: (x, y, shift) => {
                var point = eventBlock.mapToItem(column, x, y)
                column.dragPointer(modelData.uid, point.x, point.y, shift)
            }
            onDragFinished: column.dragFinished()
            onDragCanceled: column.dragCanceled()
            onResizeStarted: (uid, edge) => column.resizeStarted(uid, edge)
            onResizeMoved: (x, y, shift) => {
                var point = eventBlock.mapToItem(column, x, y)
                column.resizePointer(column.dayData.dateText, point.y,
                                     column.height, shift)
            }
            onResizeFinished: column.resizeFinished()
            onResizeCanceled: column.resizeCanceled()
        }
    }

    CurrentTimeIndicator {
        x: 0
        width: column.width
        y: column.currentTimeData.topRatio * column.gridHeight
        indicatorVisible: column.currentTimeData.visible === true
                          && column.currentTimeData.dayIndex === column.dayData.dayIndex
        timeLabel: column.currentTimeData.timeLabel || ""
    }
}
