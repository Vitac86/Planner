import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../theme"

// Keep the task list visible while selecting a range in a small window.
Panel {
    id: toolbar
    property var vm: null
    property bool compact: false
    readonly property bool narrow: width < 560
    signal deleteRequested()

    implicitHeight: actions.implicitHeight + 16
    borderColor: Theme.accentSoftBorder
    color: Theme.accentSoft
    Accessible.role: Accessible.ToolBar
    Accessible.name: vm ? vm.selectionStatus : "Пакетные действия"

    RowLayout {
        id: actions
        anchors.fill: parent
        anchors.margins: 8
        spacing: 6
        Label {
            Layout.leftMargin: 6
            Layout.fillWidth: true
            text: toolbar.vm ? "Выбрано " + toolbar.vm.selectedCount : ""
            font.pixelSize: Theme.fontBody
            font.weight: Font.DemiBold
            color: Theme.textPrimary
            elide: Text.ElideRight
        }
        AppButton {
            text: toolbar.narrow ? "" : "Выполнить"
            iconName: "check"
            Accessible.name: "Выполнить выбранные задачи"
            ToolTip.visible: hovered && toolbar.narrow
            ToolTip.text: Accessible.name
            onClicked: toolbar.vm.bulkComplete()
        }
        AppButton {
            text: toolbar.narrow ? "" : "На завтра"
            iconName: "calendar"
            Accessible.name: "Перенести выбранные задачи на завтра"
            ToolTip.visible: hovered && toolbar.narrow
            ToolTip.text: Accessible.name
            onClicked: toolbar.vm.bulkPostponeTomorrow()
        }
        AppButton {
            objectName: "bulkOptions"
            text: "Ещё"
            iconName: "chevron-down"
            onClicked: more.open()
            AppMenu {
                id: more
                width: 226
                y: parent.height
                x: parent.width - width
                MenuItem { text: "Вернуть в работу"; onTriggered: toolbar.vm.bulkRestore() }
                MenuItem { text: "Снять дату"; onTriggered: toolbar.vm.bulkUnschedule() }
                AppMenu {
                    id: priorities
                    title: "Приоритет"
                    Instantiator {
                        model: Theme.priorityNames
                        delegate: MenuItem {
                            required property int index
                            required property string modelData
                            text: modelData
                            onTriggered: toolbar.vm.bulkSetPriority(index)
                        }
                        onObjectAdded: (index, object) => priorities.insertItem(index, object)
                        onObjectRemoved: (index, object) => priorities.removeItem(object)
                    }
                }
                component TagMenu: AppMenu {
                    id: tags
                    property bool adding: true
                    title: adding ? "Добавить тег" : "Убрать тег"
                    enabled: count > 0
                    Instantiator {
                        model: toolbar.vm && toolbar.visible ? toolbar.vm.availableTags : []
                        delegate: MenuItem {
                            required property var modelData
                            text: modelData.name
                            onTriggered: {
                                if (tags.adding) toolbar.vm.bulkAddTag(modelData.id)
                                else toolbar.vm.bulkRemoveTag(modelData.id)
                            }
                        }
                        onObjectAdded: (index, object) => tags.insertItem(index, object)
                        onObjectRemoved: (index, object) => tags.removeItem(object)
                    }
                }
                TagMenu {}
                TagMenu { adding: false }
            }
        }
        IconButton {
            iconName: "trash"
            tip: "Удалить выбранные задачи"
            hoverGlyphColor: Theme.danger
            hoverBg: Theme.dangerSoft
            onClicked: toolbar.deleteRequested()
        }
        IconButton {
            iconName: "close"
            tip: "Снять выбор"
            onClicked: toolbar.vm.clearSelection()
        }
    }
}
