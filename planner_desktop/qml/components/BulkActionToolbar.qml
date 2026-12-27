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

    property bool addingTag: false

    function cancelTag() {
        addingTag = false
        tagField.clear()
        tagError.text = ""
    }
    function applyTag() {
        if (!vm || !tagField.text.trim()) return
        const result = vm.createTag(tagField.text)
        if (!result.ok) {
            tagError.text = result.error
            tagField.forceActiveFocus()
            return
        }
        toolbar.cancelTag()
        vm.bulkAddTag(result.id)
    }
    onVisibleChanged: if (!visible && addingTag) cancelTag()
    implicitHeight: (addingTag ? entry.implicitHeight : actions.implicitHeight) + 16
    borderColor: Theme.accentSoftBorder
    color: Theme.accentSoft
    Accessible.role: Accessible.ToolBar
    Accessible.name: vm ? vm.selectionStatus : "Пакетные действия"

    ColumnLayout {
        id: entry
        anchors.fill: parent
        anchors.margins: 8
        visible: toolbar.addingTag
        spacing: Theme.spacingXs
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingXs
            AppTextField {
                id: tagField
                objectName: "bulkNewTagName"
                Layout.fillWidth: true
                Layout.minimumWidth: 70
                placeholderText: "Новый тег для выбранных задач"
                Accessible.name: placeholderText
                onTextEdited: tagError.text = ""
                Keys.onReturnPressed: toolbar.applyTag()
                Keys.onEnterPressed: toolbar.applyTag()
                Keys.onEscapePressed: toolbar.cancelTag()
            }
            AppButton {
                text: toolbar.narrow ? "" : "Добавить"
                iconName: "plus"
                variant: "primary"
                Accessible.name: "Добавить тег выбранным задачам"
                enabled: !!tagField.text.trim()
                onClicked: toolbar.applyTag()
            }
            IconButton {
                iconName: "close"
                tip: "Отменить добавление тега"
                onClicked: toolbar.cancelTag()
            }
        }
        Label {
            id: tagError
            Layout.fillWidth: true
            visible: text.length > 0
            textFormat: Text.PlainText
            color: Theme.danger
            wrapMode: Text.WordWrap
            Accessible.role: Accessible.AlertMessage
        }
    }

    RowLayout {
        id: actions
        visible: !toolbar.addingTag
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
                // Material returns focus to the menu button at the end of its exit animation.
                onClosed: if (toolbar.addingTag) Qt.callLater(() => {
                    if (toolbar.addingTag) tagField.forceActiveFocus()
                })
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
                MenuItem {
                    objectName: "bulkNewTagAction"
                    text: "Создать тег…"
                    onTriggered: {
                        toolbar.addingTag = true
                        Qt.callLater(() => { if (toolbar.addingTag) tagField.forceActiveFocus() })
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
