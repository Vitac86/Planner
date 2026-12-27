import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import "../theme"

// Карточка задачи с меню действий по правому клику или кнопке.
// Используется и на «Сегодня», и в «Календаре».
Item {
    id: card

    property string uid: ""
    property string title: ""
    property string notes: ""
    property string timeLabel: ""
    property bool isAllDay: false
    property int priority: 0
    property bool completed: false
    property bool overdue: false
    property bool offerToday: false
    property bool allowFocus: false
    property bool allowSnooze: true
    property bool multiSelection: false
    signal planTodayRequested(string uid)
    signal focusRequested(string title)
    signal bulkDeleteRequested()

    property bool hasPendingSync: false
    property bool isLinked: false
    property bool isScheduled: false
    property bool isRecurring: false
    property bool isSeriesOccurrence: false
    property bool isSeriesException: false
    property var tags: []
    property int tagOverflow: 0
    // Пока идёт операция (vm.busy), действия карточки выключены —
    // быстрый двойной клик не выполняет операцию дважды.
    property bool actionsEnabled: true

    property bool hovered: hoverHandler.hovered
    property bool selected: false
    signal toggled(string uid)
    signal editRequested(string uid)
    signal tagsRequested(string uid)
    signal deleteRequested(string uid)
    signal selectRequested(string uid)
    signal selectionRequested(string uid, bool ctrl, bool shift)
    signal snoozeRequested(string uid, Item anchor)
    signal duplicateRequested(string uid)
    signal tagClicked(string name)

    implicitHeight: Math.max(content.implicitHeight + 24, 62)
    activeFocusOnTab: true

    Accessible.role: Accessible.ListItem
    Accessible.name: title
    Accessible.description: (timeLabel.length > 0 ? timeLabel : "Без даты")
        + (isSeriesOccurrence
           ? (isSeriesException
              ? ", экземпляр локальной серии (изменён отдельно)"
              : ", экземпляр локальной серии")
           : (isRecurring ? ", экземпляр серии Google" : ""))
    Accessible.focusable: actionsEnabled
    Accessible.selected: selected

    onActiveFocusChanged: {
        if (activeFocus)
            card.selectRequested(card.uid)
    }

    Keys.onPressed: event => {
        if (!card.actionsEnabled)
            return
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            card.editRequested(card.uid)
            event.accepted = true
        } else if (event.key === Qt.Key_Space) {
            card.toggled(card.uid)
            event.accepted = true
        } else if (event.key === Qt.Key_Delete || event.key === Qt.Key_Backspace) {
            if (card.multiSelection && card.selected) card.bulkDeleteRequested()
            else card.deleteRequested(card.uid)
            event.accepted = true
        }
    }

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: Theme.radiusMedium
        color: card.selected ? Theme.accentSoft
             : card.hovered ? Theme.surfaceHover : Theme.surface
        border.color: (card.selected || card.activeFocus) ? Theme.accent
                    : card.hovered ? Theme.borderStrong : Theme.border
        border.width: (card.selected || card.activeFocus) ? 1.6 : 1

        Behavior on color { ColorAnimation { duration: 110 } }
        Behavior on border.color { ColorAnimation { duration: 110 } }

    }

    AppMenu {
        id: actions
        objectName: "taskActionsMenu"
        width: 228
        MenuItem { text: "Изменить"; onTriggered: card.editRequested(card.uid) }
        MenuItem {
            objectName: "taskTagsAction"
            text: "Изменить теги…"
            onTriggered: card.tagsRequested(card.uid)
        }
        MenuItem {
            visible: card.allowFocus && !card.completed
            height: visible ? implicitHeight : 0
            text: "Начать фокус"
            onTriggered: card.focusRequested(card.title)
        }
        MenuItem {
            visible: card.allowSnooze
            height: visible ? implicitHeight : 0
            text: "Перенести…"
            onTriggered: card.snoozeRequested(card.uid, moreButton)
        }
        MenuItem { text: "Дублировать"; onTriggered: card.duplicateRequested(card.uid) }
        MenuSeparator {}
        MenuItem { text: "Удалить…"; onTriggered: card.deleteRequested(card.uid) }
    }

    HoverHandler { id: hoverHandler }
    MouseArea {
        anchors.fill: parent
        enabled: card.actionsEnabled
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        propagateComposedEvents: true
        // Одиночный клик выделяет карточку (детали в инспекторе справа),
        // двойной — быстрый путь в редактор.
        onClicked: mouse => {
            if (mouse.button === Qt.RightButton) { actions.popup(mouse.x, mouse.y); return }
            card.forceActiveFocus()
            card.selectionRequested(
                card.uid,
                (mouse.modifiers & Qt.ControlModifier) !== 0,
                (mouse.modifiers & Qt.ShiftModifier) !== 0
            )
        }
        onDoubleClicked: {
            if (card.actionsEnabled)
                card.editRequested(card.uid)
        }
    }

    RowLayout {
        id: content
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 12
        anchors.topMargin: 12
        anchors.bottomMargin: 12
        spacing: Theme.spacingMd

        // ---- кастомная галочка выполнения ----
        Rectangle {
            id: check
            objectName: "toggleTask_" + card.uid
            Layout.alignment: Qt.AlignVCenter
            implicitWidth: 21
            implicitHeight: 21
            radius: 11
            color: card.completed ? Theme.success : "transparent"
            border.color: card.completed ? Theme.success
                        : checkHover.hovered ? Theme.accent : Theme.borderStrong
            border.width: card.completed ? 0 : 1.6
            activeFocusOnTab: true

            Accessible.role: Accessible.CheckBox
            Accessible.name: card.completed
                             ? "Снять отметку выполнения: " + card.title
                             : "Отметить выполненной: " + card.title
            Accessible.onPressAction: if (card.actionsEnabled) card.toggled(card.uid)
            Accessible.checked: card.completed
            Accessible.checkable: true
            Accessible.focusable: card.actionsEnabled

            Keys.onPressed: event => {
                if (card.actionsEnabled
                        && (event.key === Qt.Key_Space
                            || event.key === Qt.Key_Return
                            || event.key === Qt.Key_Enter)) {
                    card.toggled(card.uid)
                    event.accepted = true
                }
            }

            Behavior on color { ColorAnimation { duration: 130 } }
            Behavior on border.color { ColorAnimation { duration: 130 } }

            AppIcon {
                anchors.centerIn: parent
                name: "check"
                color: Theme.textOnAccent
                size: 15
                strokeWidth: 2.4
                visible: card.completed
                scale: card.completed ? 1.0 : 0.4
                Behavior on scale { NumberAnimation { duration: 140; easing.type: Easing.OutBack } }
            }

            HoverHandler { id: checkHover; cursorShape: Qt.PointingHandCursor }
            TapHandler {
                enabled: card.actionsEnabled
                onTapped: {
                    check.forceActiveFocus()
                    card.toggled(card.uid)
                }
            }

            Rectangle {
                anchors.fill: parent
                anchors.margins: -3
                radius: parent.radius + 3
                color: "transparent"
                border.color: Theme.focusRing
                border.width: 2
                visible: check.activeFocus
            }
        }

        ColumnLayout {
            spacing: 4
            Layout.fillWidth: true
            Layout.minimumWidth: 60
            opacity: card.completed ? 0.85 : 1.0
            Behavior on opacity { NumberAnimation { duration: 150 } }

            Label {
                text: card.title
                textFormat: Text.PlainText
                font.pixelSize: Theme.fontSubtitle
                font.family: Theme.fontFamily
                font.weight: Font.DemiBold
                font.strikeout: card.completed
                color: card.completed ? Theme.textMuted : Theme.textPrimary
                elide: Text.ElideRight
                Layout.fillWidth: true
            }

            Label {
                text: card.notes
                textFormat: Text.PlainText
                visible: card.notes.length > 0
                font.pixelSize: Theme.fontCaption
                font.family: Theme.fontFamily
                color: Theme.textMuted
                elide: Text.ElideRight
                maximumLineCount: 1
                Layout.fillWidth: true
            }

            Flow {
                Layout.fillWidth: true
                spacing: Theme.spacingXs
                visible: card.priority > 0 || (card.tags && card.tags.length > 0)
                PriorityPill { priority: card.priority }

                Repeater {
                    model: card.tags || []
                    delegate: TagChip {
                        required property var modelData
                        name: String(modelData)
                        implicitHeight: 22
                        compact: true
                        onClicked: name => card.tagClicked(name)
                    }
                }
                TagChip {
                    visible: card.tagOverflow > 0
                    implicitHeight: 22
                    name: "+" + card.tagOverflow
                    compact: true
                    Accessible.name: "Ещё тегов: " + card.tagOverflow
                    onClicked: card.tagsRequested(card.uid)
                }
            }
        }

        SeriesBadge {
            isLocalSeries: card.isSeriesOccurrence
            isGoogleSeries: card.isRecurring
            isException: card.isSeriesException
            compact: true
            Layout.alignment: Qt.AlignVCenter
        }

        Badge {
            text: card.timeLabel
            fg: card.overdue ? Theme.danger : card.isAllDay ? Theme.success : Theme.accent
            bg: card.overdue ? Theme.dangerSoft : card.isAllDay ? Theme.successSoft : Theme.accentSoft
            Layout.alignment: Qt.AlignVCenter
        }

        AppIcon {
            visible: card.hasPendingSync || card.isLinked
            size: 16
            name: card.hasPendingSync ? "refresh" : "link"
            color: card.hasPendingSync ? Theme.warningText : Theme.textMuted
            ToolTip.visible: statusHover.hovered
            ToolTip.text: card.hasPendingSync ? "Ожидает отправки в Google Calendar"
                                              : "Связано с Google Calendar"
            HoverHandler { id: statusHover }
        }
        AppButton {
            visible: card.offerToday && !card.completed && !card.isRecurring
                     && !card.isSeriesOccurrence && card.width > 500
            objectName: "moveToToday"
            text: "На сегодня"
            variant: "ghost"
            leftPadding: 6
            enabled: card.actionsEnabled
            onClicked: card.planTodayRequested(card.uid)
        }
        IconButton {
            id: moreButton
            objectName: "taskMore"
            iconName: "more"
            tip: "Действия с задачей"
            enabled: card.actionsEnabled
            onClicked: actions.popup(this, width - actions.width, height + 4)
        }
    }
}
