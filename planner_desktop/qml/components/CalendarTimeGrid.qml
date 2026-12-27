import QtQuick
import QtQuick.Controls

import "../theme"

// Reusable scrollable calendar grid. It only scales normalized ViewModel data.
Item {
    id: grid
    objectName: "calendarTimeGrid"

    property var days: []
    property var currentTimeData: ({ visible: false, dayIndex: -1 })
    property string selectedUid: ""
    property int visibleStartHour: 6
    property int visibleEndHour: 23
    property int initialScrollMinute: 480
    property bool compact: false
    property bool actionsEnabled: true
    property real selectedMinute: -1
    property bool dragging: false
    property bool resizing: false
    property var dropPreview: ({ visible: false })
    property var resizePreview: ({ visible: false })

    signal daySelected(int dayIndex)
    signal dayOverviewRequested(int dayIndex)
    signal eventSelected(string uid, string dateText)
    signal eventEditRequested(string uid)
    signal dailyRequested(string uid, string dateText)
    signal emptyTimeSelected(string dateText, int minute)
    signal emptyTimeActivated(string dateText, int minute)
    signal dragStarted(string uid, string sourceKind)
    signal dragTargetUpdated(string kind, real x, real y, real width,
                             real height, bool shift)
    signal dragFinished()
    signal dragCanceled()
    signal resizeStarted(string uid, string edge)
    signal resizeTargetUpdated(string dateText, real y, real height, bool shift)
    signal resizeFinished()
    signal resizeCanceled()
    signal interactionPointerObserved(real x, real y, bool shift)

    readonly property real rulerWidth: 66
    readonly property real hourHeight: compact ? 60 : 66
    readonly property real minDayWidth: 66
    readonly property real columnsViewportWidth: Math.max(0, width - rulerWidth)
    readonly property real columnsContentWidth:
        Math.max(columnsViewportWidth, days.length * minDayWidth)
    readonly property real dayColumnWidth:
        days.length > 0 ? columnsContentWidth / days.length : columnsContentWidth
    readonly property bool gridFocused: activeFocus || timedFlick.activeFocus
    property bool initialScrollApplied: false

    activeFocusOnTab: true
    Accessible.role: Accessible.Pane
    Accessible.name: "Почасовая сетка календаря"
    Accessible.focusable: true

    function scrollToMinute(minute) {
        var y = (minute - visibleStartHour * 60) * hourHeight / 60
        timedFlick.contentY = Math.max(0, Math.min(
            timedFlick.contentHeight - timedFlick.height,
            y - Math.min(110, timedFlick.height * 0.22)))
    }

    function revealSelectedEvent() {
        for (var day of days) {
            if (!day.isSelected) continue
            for (var event of day.timedEvents) {
                if (event.uid !== selectedUid) continue
                var top = event.topRatio * timedFlick.contentHeight
                var bottom = top + event.heightRatio * timedFlick.contentHeight
                if (top < timedFlick.contentY || bottom > timedFlick.contentY + timedFlick.height)
                    scrollToMinute(event.startMinute)
                return
            }
        }
    }

    function ensureInitialScroll(force) {
        if (initialScrollApplied && !force)
            return
        initialScrollApplied = true
        Qt.callLater(function() { grid.scrollToMinute(grid.initialScrollMinute) })
    }

    function updateInteractionPointer(x, y, shift) {
        grid.pointerViewportY = -1
        var contentX = timedFlick.contentX + x - grid.rulerWidth
        if (x < grid.rulerWidth || x > grid.width || y < allDayLane.headerHeight
                || y > grid.height || y > allDayLane.height + timedFlick.contentHeight) {
            grid.dragTargetUpdated("outside", 0, 0, 0, 0, shift)
        } else if (y <= allDayLane.height) {
            grid.dragTargetUpdated("all_day_lane", contentX, 0,
                                   grid.columnsContentWidth, 1, shift)
        } else {
            grid.pointerViewportX = x
            grid.pointerViewportY = y
            grid.pointerShift = shift
            var contentY = timedFlick.contentY + y - allDayLane.height
            grid.dragTargetUpdated("timed_grid", contentX, contentY,
                                   grid.columnsContentWidth,
                                   timedFlick.contentHeight, shift)
        }
        grid.interactionPointerObserved(x, y, shift)
    }

    property real pointerViewportX: -1
    property real pointerViewportY: -1
    property bool pointerShift: false
    property string resizeDate: ""
    readonly property real autoScrollEdge: Math.min(52, timedFlick.height / 3)
    readonly property int autoScrollDirection:
        pointerViewportY >= 0 && pointerViewportY < allDayLane.height + autoScrollEdge
        ? -1
        : pointerViewportY > height - autoScrollEdge ? 1 : 0

    Timer {
        id: dragAutoScroll
        objectName: "calendarDragAutoScroll"
        interval: 32
        repeat: true
        running: (grid.dragging || grid.resizing)
                 && grid.visible && grid.autoScrollDirection !== 0
                 && grid.Window.window && grid.Window.window.active
        onTriggered: {
            var edgeY = grid.autoScrollDirection < 0
                        ? allDayLane.height + grid.autoScrollEdge
                        : grid.height - grid.autoScrollEdge
            var distance = Math.abs(grid.pointerViewportY - edgeY)
            var speed = Math.min(18, 4 + distance * 0.22)
            var previous = timedFlick.contentY
            var next = previous + grid.autoScrollDirection * speed
            timedFlick.contentY = Math.max(0, Math.min(
                timedFlick.contentHeight - timedFlick.height, next))
            if (timedFlick.contentY === previous) return
            // Recompute the preview under a stationary pointer after scrolling.
            if (grid.dragging)
                grid.updateInteractionPointer(grid.pointerViewportX, grid.pointerViewportY,
                                              grid.pointerShift)
            else if (grid.resizing)
                grid.resizeTargetUpdated(grid.resizeDate,
                    grid.pointerViewportY - allDayLane.height + timedFlick.contentY,
                    timedFlick.contentHeight, grid.pointerShift)
        }
    }

    onVisibleChanged: if (visible) ensureInitialScroll(false)
    Component.onCompleted: ensureInitialScroll(false)

    CalendarAllDayLane {
        id: allDayLane
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        days: grid.days
        selectedUid: grid.selectedUid
        rulerWidth: grid.rulerWidth
        dayColumnWidth: grid.dayColumnWidth
        horizontalOffset: timedFlick.contentX
        actionsEnabled: grid.actionsEnabled
        onDaySelected: index => grid.daySelected(index)
        maxVisibleEvents: grid.height < 280 ? 1 : 3
        onDayOverviewRequested: index => grid.dayOverviewRequested(index)
        onEventSelected: (uid, dateText) => {
            grid.forceActiveFocus()
            grid.eventSelected(uid, dateText)
        }
        onEventEditRequested: uid => grid.eventEditRequested(uid)
        onDailyRequested: (uid, dateText) => grid.dailyRequested(uid, dateText)
        onDragStarted: (uid, sourceKind) => grid.dragStarted(uid, sourceKind)
        onDragPointer: (uid, x, y, shift) => grid.updateInteractionPointer(x, y, shift)
        onDragFinished: grid.dragFinished()
        onDragCanceled: grid.dragCanceled()
    }

    Item {
        id: timedViewport
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: allDayLane.bottom
        anchors.bottom: parent.bottom
        clip: true

        Rectangle { anchors.fill: parent; color: Theme.surface }

        // Ruler is vertically synchronized but horizontally fixed.
        Item {
            id: rulerClip
            width: grid.rulerWidth
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            clip: true
            z: 10
            Rectangle { anchors.fill: parent; color: Theme.surface }
            CalendarTimeRuler {
                width: parent.width
                y: -timedFlick.contentY
                visibleStartHour: grid.visibleStartHour
                visibleEndHour: grid.visibleEndHour
                hourHeight: grid.hourHeight
            }
            Rectangle {
                anchors.right: parent.right
                width: 1
                height: parent.height
                color: Theme.borderStrong
            }
        }

        Flickable {
            id: timedFlick
            objectName: "calendarTimedFlick"
            anchors.left: parent.left
            anchors.leftMargin: grid.rulerWidth
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            contentWidth: grid.columnsContentWidth
            contentHeight: (grid.visibleEndHour - grid.visibleStartHour) * grid.hourHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            flickableDirection: Flickable.HorizontalAndVerticalFlick
            activeFocusOnTab: true
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

            // Keep one hit area behind all columns. The first click can
            // rebuild the day delegates before Qt delivers a double click.
            MouseArea {
                width: timedFlick.contentWidth
                height: timedFlick.contentHeight
                enabled: grid.actionsEnabled
                function choose(mouse, activate) {
                    var index = Math.floor(mouse.x / grid.dayColumnWidth)
                    if (index < 0 || index >= grid.days.length) return
                    var step = mouse.modifiers & Qt.ShiftModifier ? 5 : 15
                    var raw = grid.visibleStartHour * 60 + mouse.y / grid.hourHeight * 60
                    var minute = Math.min(grid.visibleEndHour * 60 - step,
                                          Math.round(raw / step) * step)
                    var dateText = grid.days[index].dateText
                    if (activate)
                        grid.emptyTimeActivated(dateText, minute)
                    else
                        grid.emptyTimeSelected(dateText, minute)
                }
                onClicked: mouse => choose(mouse, false)
                onDoubleClicked: mouse => choose(mouse, true)
            }

            Row {
                width: grid.columnsContentWidth
                height: timedFlick.contentHeight

                Repeater {
                    model: grid.days
                    delegate: CalendarDayColumn {
                        required property var modelData
                        width: grid.dayColumnWidth
                        dayData: modelData
                        currentTimeData: grid.currentTimeData
                        selectedUid: grid.selectedUid
                        visibleStartHour: grid.visibleStartHour
                        visibleEndHour: grid.visibleEndHour
                        hourHeight: grid.hourHeight
                        actionsEnabled: grid.actionsEnabled
                        onEventSelected: uid => {
                            grid.forceActiveFocus()
                            grid.eventSelected(uid, modelData.dateText)
                        }
                        onEventEditRequested: uid => grid.eventEditRequested(uid)
                        onDailyRequested: (uid, dateText) => grid.dailyRequested(uid, dateText)
                        selectedMinute: modelData.isSelected ? grid.selectedMinute : -1
                        onDragStarted: (uid, sourceKind) => grid.dragStarted(uid, sourceKind)
                        onDragPointer: function(uid, x, y, shift) {
                            var point = mapToItem(grid, x, y)
                            grid.updateInteractionPointer(point.x, point.y, shift)
                        }
                        onDragFinished: grid.dragFinished()
                        onDragCanceled: grid.dragCanceled()
                        onResizeStarted: (uid, edge) => grid.resizeStarted(uid, edge)
                        onResizePointer: (dateText, y, height, shift) => {
                            grid.resizeDate = dateText
                            grid.pointerShift = shift
                            grid.pointerViewportY = allDayLane.height + y
                                                    - timedFlick.contentY
                            grid.resizeTargetUpdated(dateText, y, height, shift)
                        }
                        onResizeFinished: grid.resizeFinished()
                        onResizeCanceled: grid.resizeCanceled()
                    }
                }
            }
        }
    }

    CalendarDropPreview {
        id: dragPreviewItem
        previewData: grid.dropPreview
        x: grid.rulerWidth + previewData.dayIndex * grid.dayColumnWidth
           - timedFlick.contentX + 3
        y: previewData.zoneKind === "all_day_lane"
           ? allDayLane.headerHeight + 4
           : allDayLane.height + previewData.topRatio * timedFlick.contentHeight
             - timedFlick.contentY
        width: Math.max(36, grid.dayColumnWidth - 6)
        height: previewData.zoneKind === "all_day_lane"
                ? 28 : Math.max(20, previewData.heightRatio * timedFlick.contentHeight)
    }

    CalendarDropPreview {
        previewData: grid.resizePreview
        x: grid.rulerWidth + previewData.dayIndex * grid.dayColumnWidth
           - timedFlick.contentX + 3
        y: allDayLane.height + previewData.topRatio * timedFlick.contentHeight
           - timedFlick.contentY
        width: Math.max(36, grid.dayColumnWidth - 6)
        height: Math.max(20, previewData.heightRatio * timedFlick.contentHeight)
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: -2
        radius: Theme.radiusMedium
        color: "transparent"
        border.color: Theme.focusRing
        border.width: 2
        visible: grid.activeFocus
        z: 30
    }

    onDraggingChanged: if (!dragging) pointerViewportY = -1
    onResizingChanged: if (!resizing) pointerViewportY = -1
}
